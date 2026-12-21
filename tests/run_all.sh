#!/usr/bin/env bash
# Runs the official tester against Webserv.
#
# Usage: ./tests/run_all.sh             starts Webserv with config/tester.conf
#        ./tests/run_all.sh --no-server uses an already running server
#
# Variables: HOST, PORT, SERVER_BIN, CONF.

set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT" || exit 2

HOST="${HOST:-localhost}"
PORT="${PORT:-8080}"
SERVER_BIN="${SERVER_BIN:-./webserv}"
CONF="${CONF:-config/tester.conf}"
TESTER="./tests/tester"
LOG="${TMPDIR:-/tmp}/webserv_tests_server.log"

START_SERVER=1
for arg in "$@"; do
	case "$arg" in
		--no-server) START_SERVER=0 ;;
		-h|--help)
			sed -n '2,8p' "$0"
			exit 0
			;;
		*)
			echo "Argumento desconhecido: $arg"
			exit 2
			;;
	esac
done

port_open() { ( exec 3<>"/dev/tcp/$HOST/$PORT" ) 2>/dev/null; }

if [ ! -x "$TESTER" ]; then
	echo "Tester oficial '$TESTER' nao encontrado ou sem permissao."
	exit 2
fi

SERVER_PID=""
cleanup() {
	if [ -n "$SERVER_PID" ] && kill -0 "$SERVER_PID" 2>/dev/null; then
		kill "$SERVER_PID" 2>/dev/null
		wait "$SERVER_PID" 2>/dev/null
	fi
}
trap cleanup EXIT
trap 'exit 130' INT TERM

if [ "$START_SERVER" -eq 1 ]; then
	[ -x "$SERVER_BIN" ] || { echo "Binario '$SERVER_BIN' nao encontrado (rode make)."; exit 2; }
	[ -f "$CONF" ] || { echo "Config '$CONF' nao encontrada."; exit 2; }
	if port_open; then
		echo "Ja existe algo escutando em $HOST:$PORT."
		echo "Pare esse servidor, ou use --no-server para testa-lo."
		exit 2
	fi

	"$SERVER_BIN" "$CONF" >"$LOG" 2>&1 &
	SERVER_PID=$!
	for _ in $(seq 1 50); do
		port_open && break
		if ! kill -0 "$SERVER_PID" 2>/dev/null; then
			echo "O servidor terminou ao iniciar. Ultimas linhas do log ($LOG):"
			tail -n 20 "$LOG"
			SERVER_PID=""
			exit 2
		fi
		sleep 0.1
	done
	port_open || {
		echo "O servidor nao abriu $HOST:$PORT em 5s. Log ($LOG):"
		tail -n 20 "$LOG"
		exit 2
	}
	echo "Servidor iniciado (pid $SERVER_PID, config $CONF, log $LOG)"
elif ! port_open; then
	echo "Nenhum servidor escutando em $HOST:$PORT (--no-server)."
	exit 2
fi

yes '' | "$TESTER" "http://$HOST:$PORT"
tester_status=${PIPESTATUS[1]}
exit "$tester_status"
