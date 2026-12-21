#!/usr/bin/env python3
"""
Testa o CGI do webserv (cgi_tester) atraves do SEU servidor HTTP.

Reproduz o que o binario cgi_tester verifica:
  - PATH_INFO deve existir e ser igual ao caminho da URL (sem query string)
  - sem o header X-Secret-Header-For-Test -> corpo devolvido em MAIUSCULAS
  - com o header                          -> corpo = 1o caractere do header repetido N vezes
  - corpo e tamanho devolvidos precisam bater byte a byte

Uso:
  python3 test_cgi.py --port 8080                       # config do subject + CGI em /directory/youpi.bla
  python3 test_cgi.py --port 8080 --suite cgi --big-mb 100
  python3 test_cgi.py --port 8080 --suite config

Requer Python 3.7+. Nao instala nada. Codigo de saida: 0 = tudo ok, 1 = algum teste falhou.
"""
import argparse
import random
import socket
import string
import sys
import threading
import time

SECRET = "X-Secret-Header-For-Test"

# Mensagens que o proprio CGI imprime quando o ambiente que o servidor montou esta errado
CGI_ENV_ERRORS = [
    ("cgi: no REQUEST_METHOD",
     "o servidor nao exportou REQUEST_METHOD no ambiente do CGI."),
    ("cgi: invalid SERVER_PROTOCOL",
     "SERVER_PROTOCOL invalido; precisa ser algo como 'HTTP/1.1'."),
    ("cgi: bad CONTENT_LENGTH",
     "CONTENT_LENGTH exportado nao e um inteiro valido (ou esta vazio/com lixo)."),
    ("cgi: failed to parse REQUEST_URI",
     "REQUEST_URI exportado nao e uma URI valida."),
    ("cgi: failed to parse host and REQUEST_URI",
     "HTTP_HOST + REQUEST_URI nao formam uma URL valida."),
]


class Fail(Exception):
    pass


class Skip(Exception):
    pass


# --------------------------------------------------------------------------- HTTP cru
class Response:
    def __init__(self):
        self.raw_head = b""
        self.status = None
        self.reason = ""
        self.headers = {}
        self.body = b""
        self.framing = ""


def _recv_until(sock, marker, buf, deadline):
    while marker not in buf:
        buf += _recv(sock, deadline)
    return buf


def _recv(sock, deadline):
    left = deadline - time.time()
    if left <= 0:
        raise socket.timeout()
    sock.settimeout(left)
    data = sock.recv(65536)
    if not data:
        raise EOFError()
    return data


def read_response(sock, timeout, method="GET"):
    deadline = time.time() + timeout
    r = Response()
    buf = b""
    try:
        buf = _recv_until(sock, b"\r\n\r\n", buf, deadline)
    except socket.timeout:
        raise Fail("TIMEOUT (%ss) sem receber o cabecalho da resposta.\n"
                   "  -> o servidor nao respondeu: provavelmente o CGI ficou preso (stdin do CGI nao foi "
                   "fechado apos enviar o body, ou CONTENT_LENGTH maior que os bytes enviados), "
                   "o pipe de saida nao e lido, ou o servidor travou/bloqueou." % timeout)
    except EOFError:
        if not buf:
            raise Fail("o servidor fechou a conexao sem enviar NENHUMA resposta "
                       "(crash do servidor? CGI sem saida?)")
        r.raw_head = buf
        raise Fail("conexao fechada no meio do cabecalho da resposta. Recebido: %r" % buf[:200])
    head, _, rest = buf.partition(b"\r\n\r\n")
    r.raw_head = head
    lines = head.split(b"\r\n")
    try:
        proto, code, *reason = lines[0].decode("latin-1").split(" ", 2)
        r.status = int(code)
        r.reason = reason[0] if reason else ""
        if not proto.startswith("HTTP/"):
            raise ValueError
    except Exception:
        raise Fail("linha de status invalida na resposta: %r\n"
                   "  -> se isso parece texto do CGI, o servidor repassou a saida crua do CGI "
                   "sem traduzir 'Status: ...' para 'HTTP/1.1 ...'." % lines[0][:200])
    for ln in lines[1:]:
        k, _, v = ln.decode("latin-1").partition(":")
        r.headers[k.strip().lower()] = v.strip()

    te = r.headers.get("transfer-encoding", "").lower()
    cl = r.headers.get("content-length")
    body = b""
    try:
        if "chunked" in te:
            r.framing = "chunked"
            data = rest
            while True:
                data = _recv_until(sock, b"\r\n", data, deadline)
                size_line, _, data = data.partition(b"\r\n")
                try:
                    size = int(size_line.split(b";")[0].strip(), 16)
                except ValueError:
                    raise Fail("chunk com tamanho invalido na resposta: %r" % size_line[:40])
                while len(data) < size + 2:
                    data += _recv(sock, deadline)
                body += data[:size]
                if data[size:size + 2] != b"\r\n":
                    raise Fail("chunk sem CRLF final (framing chunked quebrado)")
                data = data[size + 2:]
                if size == 0:
                    break
        elif cl is not None:
            r.framing = "content-length"
            try:
                n = int(cl)
            except ValueError:
                raise Fail("Content-Length invalido na resposta: %r" % cl)
            data = rest
            while len(data) < n:
                data += _recv(sock, deadline)
            body = data[:n]
        else:
            r.framing = "ate fechar conexao"
            data = rest
            if method != "HEAD":
                try:
                    while True:
                        data += _recv(sock, deadline)
                except EOFError:
                    pass
            body = data
    except socket.timeout:
        raise Fail("TIMEOUT (%ss) lendo a resposta (framing=%s, ja recebi %d bytes de corpo).\n"
                   "  Causas comuns: o servidor nao fechou o stdin do CGI apos enviar o body "
                   "(o CGI fica esperando EOF), nao detecta o fim da saida do CGI, ou "
                   "Content-Length maior que o corpo real." % (timeout, r.framing, len(body)))
    except EOFError:
        raise Fail("o servidor fechou a conexao antes do fim do corpo (framing=%s, recebi %d bytes)."
                   % (r.framing, len(body)))
    r.body = body
    return r


def send_request(host, port, method, path, headers, body=None, chunked=False,
                 chunk_size=8192, timeout=30):
    """Envia a requisicao numa thread (evita deadlock com corpos grandes) e le a resposta."""
    s = socket.create_connection((host, port), timeout=timeout)
    h = [("Host", "%s:%d" % (host, port)), ("Connection", "close")]
    h += list(headers)
    if body is not None:
        if chunked:
            h.append(("Transfer-Encoding", "chunked"))
        else:
            h.append(("Content-Length", str(len(body))))
    head = ("%s %s HTTP/1.1\r\n" % (method, path)
            + "".join("%s: %s\r\n" % kv for kv in h) + "\r\n").encode("latin-1")

    err = []

    def sender():
        try:
            s.sendall(head)
            if body is None:
                return
            if chunked:
                for i in range(0, len(body), chunk_size):
                    c = body[i:i + chunk_size]
                    s.sendall(b"%x\r\n" % len(c) + c + b"\r\n")
                s.sendall(b"0\r\n\r\n")
            else:
                s.sendall(body)
        except OSError as e:  # servidor pode responder e fechar antes
            err.append(e)

    t = threading.Thread(target=sender, daemon=True)
    t.start()
    try:
        return read_response(s, timeout, method)
    finally:
        s.close()


# --------------------------------------------------------------------------- checagens
def explain_cgi_text(resp):
    """Se o corpo contem texto de erro do CGI, explica a causa."""
    txt = resp.body[:400].decode("latin-1")
    if "PATH_INFO not found" in txt:
        return ("O CGI respondeu 'PATH_INFO not found': o servidor NAO exportou a variavel de "
                "ambiente PATH_INFO (ou exportou vazia).")
    if "PATH_INFO incorrect" in txt:
        return ("O CGI respondeu 'PATH_INFO incorrect': PATH_INFO exportada e diferente do caminho "
                "da URL (REQUEST_URI sem a query string, decodificado). Este CGI espera o caminho "
                "COMPLETO, ex.: URL /cgi/x/extra -> PATH_INFO=/cgi/x/extra "
                "(e nao so '/extra'). Se nao exporta REQUEST_URI, SCRIPT_NAME precisa ser vazio.")
    for needle, why in CGI_ENV_ERRORS:
        if needle in txt:
            return "O CGI abortou com '%s...': %s" % (needle, why)
    return None


def check_status_200(resp, what):
    if resp.status == 200:
        return
    hint = explain_cgi_text(resp)
    msg = "status esperado 200, recebido %s %s" % (resp.status, resp.reason)
    if hint:
        msg += "\n  -> " + hint
    else:
        msg += "\n  corpo recebido (inicio): %r" % resp.body[:200]
        if resp.status in (404, 403, 405):
            msg += "\n  -> verifique --path e se a rota/location aceita esse metodo e executa CGI."
        elif resp.status >= 500:
            msg += ("\n  -> o servidor falhou ao executar o CGI (caminho do binario, permissao de "
                    "execucao, fork/exec/pipe) ou o CGI retornou erro.")
    raise Fail(msg)


def first_diff(expected, got):
    n = min(len(expected), len(got))
    for i in range(n):
        if expected[i] != got[i]:
            return i
    return n if len(expected) != len(got) else -1


def check_body(resp, expected, what, upper_alt=None):
    got = resp.body
    hint = explain_cgi_text(resp)
    if hint and got != expected:
        raise Fail("o corpo recebido e uma mensagem de erro do CGI, nao o eco esperado:\n"
                   "  recebido: %r\n  -> %s" % (got[:120], hint))
    if upper_alt is not None and got == upper_alt and got != expected:
        raise Fail("o CGI funcionou, mas NAO viu o header %s (devolveu o eco em MAIUSCULAS em vez do "
                   "caractere repetido).\n  -> o servidor precisa exportar cada header da requisicao como "
                   "variavel HTTP_<NOME_EM_MAIUSCULAS_COM_UNDERSCORE>, aqui: "
                   "HTTP_X_SECRET_HEADER_FOR_TEST=<valor>." % SECRET)
    if len(got) != len(expected):
        extra = ""
        if len(got) < len(expected):
            extra = ("\n  -> corpo truncado: body da requisicao nao chegou inteiro ao CGI (stdin "
                     "cortado/nao esvaziado), ou a resposta do CGI foi cortada.")
        else:
            extra = ("\n  -> corpo maior que o esperado: o servidor pode estar enviando lixo, "
                     "headers do CGI misturados no corpo ou chunked sem decodificar.")
        raise Fail("TAMANHO do corpo errado (CGI: 'bad cgi returned size body'): "
                   "esperado %d bytes, recebido %d.%s\n  recebido (inicio): %r"
                   % (len(expected), len(got), extra, got[:80]))
    d = first_diff(expected, got)
    if d != -1:
        lo = max(0, d - 10)
        raise Fail("CONTEUDO do corpo errado (CGI: 'bad cgi returned body content'): "
                   "primeira diferenca no byte %d.\n  esperado ...%r\n  recebido ...%r"
                   % (d, expected[lo:d + 20], got[lo:d + 20]))


def rand_text(n, alphabet=string.ascii_letters + string.digits + " \n"):
    r = random.Random(1234 + n)
    return "".join(r.choice(alphabet) for _ in range(n)).encode()


# --------------------------------------------------------------------------- testes
class Ctx:
    def __init__(self, a):
        self.host, self.port, self.path = a.host, a.port, a.path.rstrip("/")
        self.timeout, self.big = a.timeout, a.big_mb
        self.base = a.path
        self.bla = a.path.split("?")[0].endswith(".bla") and not a.force_extra

    def req(self, *a, **k):
        k.setdefault("timeout", self.timeout)
        return send_request(self.host, self.port, *a, **k)


def t_sem_body(c):
    """GET sem corpo: CGI deve rodar (PATH_INFO ok) e devolver 200 com corpo vazio."""
    if c.bla:
        raise Skip("rota termina em .bla (so POST chama o CGI na sua config); coberto por 'POST com body vazio'")
    r = c.req("GET", c.base, [])
    check_status_200(r, "GET")
    check_body(r, b"", "GET")


def t_path_info_simples(c):
    """POST com body: PATH_INFO == caminho da URL."""
    body = b"hello path info"
    r = c.req("POST", c.base, [], body)
    check_status_200(r, "POST")
    check_body(r, body.upper(), "POST")


def t_path_info_extra(c):
    """URL com segmentos extras depois do script: PATH_INFO deve ser o caminho completo."""
    if c.bla:
        raise Skip("a URL precisa terminar em .bla para chamar o CGI; use --force-extra para forcar")
    body = b"extra segments"
    r = c.req("POST", c.base + "/extra/segments", [], body)
    check_status_200(r, "POST extra")
    check_body(r, body.upper(), "POST extra")


def t_path_info_query(c):
    """Query string NAO pode entrar em PATH_INFO."""
    body = b"query string"
    r = c.req("POST", c.base + "?a=1&b=two", [], body)
    check_status_200(r, "POST query")
    check_body(r, body.upper(), "POST query")


def t_path_info_query_extra(c):
    """Segmentos extras + query string."""
    if c.bla:
        raise Skip("a URL precisa terminar em .bla para chamar o CGI; use --force-extra para forcar")
    body = b"extra e query"
    r = c.req("POST", c.base + "/x/y?foo=bar", [], body)
    check_status_200(r, "POST extra+query")
    check_body(r, body.upper(), "POST extra+query")


def t_path_info_percent(c):
    """Caminho com %-encoding: PATH_INFO deve estar DECODIFICADO (igual a URL.Path)."""
    if c.bla:
        raise Skip("a URL precisa terminar em .bla para chamar o CGI; use --force-extra para forcar")
    body = b"percent"
    r = c.req("POST", c.base + "/a%20b", [], body)
    check_status_200(r, "POST percent")
    check_body(r, body.upper(), "POST percent")


def t_upper_pequeno(c):
    body = b"Hello, World! abc XYZ 123"
    r = c.req("POST", c.base, [], body)
    check_status_200(r, "POST")
    check_body(r, b"HELLO, WORLD! ABC XYZ 123", "upper")


def t_body_vazio_post(c):
    r = c.req("POST", c.base, [], b"")
    check_status_200(r, "POST vazio")
    check_body(r, b"", "POST vazio")


def t_secret_um_char(c):
    body = rand_text(1000)
    r = c.req("POST", c.base, [(SECRET, "Z")], body)
    check_status_200(r, "secret")
    check_body(r, b"Z" * len(body), "secret", body.upper())


def t_secret_varios_chars(c):
    """So o 1o caractere do valor do header e usado."""
    body = rand_text(500)
    r = c.req("POST", c.base, [(SECRET, "abcdef")], body)
    check_status_200(r, "secret")
    check_body(r, b"a" * len(body), "secret", body.upper())


def t_secret_case_insensitive(c):
    """Header em minusculas deve chegar ao CGI como HTTP_X_SECRET_HEADER_FOR_TEST."""
    body = rand_text(300)
    r = c.req("POST", c.base, [(SECRET.lower(), "q")], body)
    check_status_200(r, "secret lower")
    check_body(r, b"q" * len(body), "secret lower", body.upper())


def t_secret_ausente_nao_vaza(c):
    """Sem o header, o resultado NAO pode ser a repeticao de um caractere (header 'grudado' de outra requisicao)."""
    body = rand_text(200)
    r = c.req("POST", c.base, [], body)
    check_status_200(r, "sem secret")
    check_body(r, body.upper(), "sem secret")


def t_medio(c):
    body = rand_text(100_000)
    r = c.req("POST", c.base, [], body)
    check_status_200(r, "100KB")
    check_body(r, body.upper(), "100KB")


def t_grande(c):
    n = c.big * 1024 * 1024
    body = rand_text(65536) * (n // 65536)
    r = c.req("POST", c.base, [], body, timeout=max(c.timeout, 120))
    check_status_200(r, "grande")
    check_body(r, body.upper(), "grande")


def t_grande_secret(c):
    n = c.big * 1024 * 1024
    body = rand_text(65536) * (n // 65536)
    r = c.req("POST", c.base, [(SECRET, "K")], body, timeout=max(c.timeout, 120))
    check_status_200(r, "grande secret")
    check_body(r, b"K" * len(body), "grande secret", body.upper())


def t_chunked(c):
    """Requisicao chunked: o servidor deve DECODIFICAR e entregar o body puro no stdin do CGI."""
    body = rand_text(50_000)
    r = c.req("POST", c.base, [], body, chunked=True, chunk_size=1000)
    check_status_200(r, "chunked")
    check_body(r, body.upper(), "chunked")


def t_chunked_secret(c):
    body = rand_text(20_000)
    r = c.req("POST", c.base, [(SECRET, "M")], body, chunked=True, chunk_size=777)
    check_status_200(r, "chunked secret")
    check_body(r, b"M" * len(body), "chunked secret", body.upper())


def t_chunked_grande(c):
    n = c.big * 1024 * 1024
    body = rand_text(65536) * (n // 65536)
    r = c.req("POST", c.base, [], body, chunked=True, chunk_size=65536,
              timeout=max(c.timeout, 120))
    check_status_200(r, "chunked grande")
    check_body(r, body.upper(), "chunked grande")


def t_keep_alive_sequencial(c):
    """Varias requisicoes seguidas: nada de estado 'sobrando' entre execucoes do CGI."""
    for i in range(5):
        body = rand_text(100 + i)
        hdr = [(SECRET, "A")] if i % 2 else []
        r = c.req("POST", c.base, hdr, body)
        check_status_200(r, "seq %d" % i)
        check_body(r, (b"A" * len(body)) if i % 2 else body.upper(), "seq %d" % i,
                   body.upper() if i % 2 else None)


def t_resposta_framing(c):
    """A resposta HTTP precisa ter framing valido (Content-Length correto ou chunked) e nao vazar headers CGI."""
    r = c.req("POST", c.base, [], b"framing")
    check_status_200(r, "framing")
    for k in ("status",):
        if k in r.headers:
            raise Fail("o header CGI 'Status:' vazou para a resposta HTTP final (deve ser removido e "
                       "convertido na status line).")
    if r.framing == "ate fechar conexao":
        raise Fail("resposta sem Content-Length nem chunked (so termina ao fechar a conexao). O CGI "
                   "nao envia Content-Length, entao o servidor deve calcula-lo ou usar chunked.")


# --------------------------------------------------------------------------- testes da CONFIG do subject
def expect_status(r, codes, what, hint=""):
    codes = codes if isinstance(codes, (list, tuple, set)) else [codes]
    if r.status in codes:
        return
    raise Fail("%s: esperado status %s, recebido %s %s%s\n  corpo (inicio): %r"
               % (what, "/".join(map(str, sorted(codes))), r.status, r.reason,
                  ("\n  -> " + hint) if hint else "", r.body[:120]))


def t_cfg_get_root(c):
    """GET / -> 200"""
    expect_status(c.req("GET", "/", []), 200, "GET /",
                  "'/' precisa responder GET.")


def t_cfg_post_root(c):
    """POST / -> 405 (so GET permitido)"""
    expect_status(c.req("POST", "/", [], b"x"), 405, "POST /",
                  "'/' deve aceitar SOMENTE GET; metodos nao permitidos devem dar 405 "
                  "(nao 200/404/403/501).")


def t_cfg_delete_root(c):
    """DELETE / -> 405 (so GET permitido)"""
    expect_status(c.req("DELETE", "/", []), 405, "DELETE /",
                  "'/' deve aceitar SOMENTE GET.")


def t_cfg_dir_get(c):
    """GET /directory/ -> 200 e e o conteudo de youpi.bad_extension (index)"""
    a = c.req("GET", "/directory/", [])
    expect_status(a, 200, "GET /directory/",
                  "/directory/ tem root=YoupiBanane e index youpi.bad_extension; verifique root, "
                  "index e se a pasta YoupiBanane existe no caminho certo.")
    b = c.req("GET", "/directory/youpi.bad_extension", [])
    expect_status(b, 200, "GET /directory/youpi.bad_extension")
    if a.body != b.body:
        raise Fail("GET /directory/ deveria devolver o MESMO conteudo de youpi.bad_extension (index), "
                   "mas difere (%d vs %d bytes).\n  -> o index da rota nao esta apontando para "
                   "youpi.bad_extension, ou esta listando o diretorio." % (len(a.body), len(b.body)))


def t_cfg_dir_noslash(c):
    """GET /directory (sem barra) -> 200 ou redirect para /directory/"""
    r = c.req("GET", "/directory", [])
    if r.status == 200:
        return
    if r.status in (301, 302, 307, 308) and r.headers.get("location", "").rstrip("/").endswith("/directory"):
        return
    expect_status(r, 200, "GET /directory",
                  "sem barra final deve responder 200 (como /directory/) ou redirecionar para /directory/.")


def t_cfg_nop_index(c):
    """GET /directory/nop/ -> index youpi.bad_extension da subpasta"""
    a = c.req("GET", "/directory/nop/", [])
    expect_status(a, 200, "GET /directory/nop/",
                  "o index (youpi.bad_extension) tambem vale para subdiretorios.")
    b = c.req("GET", "/directory/nop/youpi.bad_extension", [])
    expect_status(b, 200, "GET /directory/nop/youpi.bad_extension")
    if a.body != b.body:
        raise Fail("GET /directory/nop/ deveria devolver o conteudo de nop/youpi.bad_extension.")


def t_cfg_nop_other(c):
    """GET /directory/nop/other.pouic -> 200"""
    expect_status(c.req("GET", "/directory/nop/other.pouic", []), 200,
                  "GET /directory/nop/other.pouic")


def t_cfg_yeah_file(c):
    """GET /directory/Yeah/not_happy.bad_extension -> 200"""
    expect_status(c.req("GET", "/directory/Yeah/not_happy.bad_extension", []), 200,
                  "GET /directory/Yeah/not_happy.bad_extension")


def t_cfg_yeah_dir(c):
    """GET /directory/Yeah/ -> 404 (sem youpi.bad_extension e sem autoindex) [inferido]"""
    expect_status(c.req("GET", "/directory/Yeah/", []), 404, "GET /directory/Yeah/",
                  "Yeah nao tem youpi.bad_extension; sem index e sem autoindex deve dar 404 "
                  "(inferido da config; se o seu autoindex estiver ligado de proposito, ignore).")


def t_cfg_notfound(c):
    """GET /directory/oulalala -> 404"""
    expect_status(c.req("GET", "/directory/oulalala", []), 404, "GET /directory/oulalala")


def t_cfg_post_dir_non_bla(c):
    """POST /directory/youpi.bad_extension -> 405 (so .bla aceita POST)"""
    expect_status(c.req("POST", "/directory/youpi.bad_extension", [], b"x"), 405,
                  "POST /directory/youpi.bad_extension",
                  "/directory/ e GET only; apenas arquivos .bla aceitam POST (via CGI).")


def t_cfg_post_body_ok(c):
    """POST /post_body com 100 bytes -> 200 (maxBody 100)"""
    expect_status(c.req("POST", "/post_body", [], b"a" * 100), 200, "POST /post_body (100 bytes)",
                  "o limite e 100 bytes INCLUSIVE; 100 deve passar.")


def t_cfg_post_body_small(c):
    """POST /post_body com 10 bytes -> 200"""
    expect_status(c.req("POST", "/post_body", [], b"a" * 10), 200, "POST /post_body (10 bytes)",
                  "/post_body deve aceitar qualquer POST ate 100 bytes.")


def t_cfg_post_body_too_big(c):
    """POST /post_body com 101 bytes -> 413"""
    expect_status(c.req("POST", "/post_body", [], b"a" * 101), 413, "POST /post_body (101 bytes)",
                  "acima de maxBody=100 deve responder 413 Payload Too Large.")


def t_cfg_post_body_chunked_big(c):
    """POST /post_body chunked com 1000 bytes -> 413"""
    expect_status(c.req("POST", "/post_body", [], b"a" * 1000, chunked=True, chunk_size=100), 413,
                  "POST /post_body (chunked, 1000 bytes)",
                  "o limite tambem vale para corpo chunked (some os bytes DECODIFICADOS).")


def t_cfg_bla_not_limited(c):
    """O limite de 100 bytes e so de /post_body: .bla aceita corpo maior"""
    body = b"abc" * 1000
    r = c.req("POST", c.base, [], body)
    check_status_200(r, "POST .bla 3000 bytes")
    check_body(r, body.upper(), ".bla 3000 bytes")


CONFIG_TESTS = [
    ("GET / -> 200", t_cfg_get_root),
    ("POST / -> 405", t_cfg_post_root),
    ("DELETE / -> 405", t_cfg_delete_root),
    ("GET /directory/ -> index youpi.bad_extension", t_cfg_dir_get),
    ("GET /directory (sem barra)", t_cfg_dir_noslash),
    ("GET /directory/nop/ -> index da subpasta", t_cfg_nop_index),
    ("GET /directory/nop/other.pouic -> 200", t_cfg_nop_other),
    ("GET /directory/Yeah/not_happy.bad_extension", t_cfg_yeah_file),
    ("GET /directory/Yeah/ -> 404", t_cfg_yeah_dir),
    ("GET /directory/oulalala -> 404", t_cfg_notfound),
    ("POST /directory/youpi.bad_extension -> 405", t_cfg_post_dir_non_bla),
    ("POST /post_body 10 bytes -> 200", t_cfg_post_body_small),
    ("POST /post_body 100 bytes -> 200", t_cfg_post_body_ok),
    ("POST /post_body 101 bytes -> 413", t_cfg_post_body_too_big),
    ("POST /post_body chunked 1000 bytes -> 413", t_cfg_post_body_chunked_big),
    ("POST .bla sem limite de 100 bytes", t_cfg_bla_not_limited),
]

CGI_TESTS = [
    ("GET sem body (PATH_INFO presente)", t_sem_body),
    ("PATH_INFO simples", t_path_info_simples),
    ("PATH_INFO com segmentos extras", t_path_info_extra),
    ("PATH_INFO sem query string", t_path_info_query),
    ("PATH_INFO extra + query", t_path_info_query_extra),
    ("PATH_INFO decodificado (%20)", t_path_info_percent),
    ("eco em MAIUSCULAS (sem header secreto)", t_upper_pequeno),
    ("POST com body vazio", t_body_vazio_post),
    ("header secreto: 1 caractere", t_secret_um_char),
    ("header secreto: usa so o 1o caractere", t_secret_varios_chars),
    ("header secreto em minusculas", t_secret_case_insensitive),
    ("sem header: sem estado residual", t_secret_ausente_nao_vaza),
    ("body 100KB", t_medio),
    ("body grande (--big-mb)", t_grande),
    ("body grande + header secreto", t_grande_secret),
    ("chunked pequeno", t_chunked),
    ("chunked + header secreto", t_chunked_secret),
    ("chunked grande", t_chunked_grande),
    ("5 requisicoes seguidas", t_keep_alive_sequencial),
    ("framing da resposta HTTP", t_resposta_framing),
]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--path", default="/directory/youpi.bla",
                    help="URL que dispara o CGI via POST (default: %(default)s)")
    ap.add_argument("--suite", choices=["all", "cgi", "config"], default="all",
                    help="all = testes da config do subject + testes do CGI (default)")
    ap.add_argument("--force-extra", action="store_true",
                    help="roda tambem os testes com segmentos extras/%%20 depois de .bla")
    ap.add_argument("--timeout", type=float, default=15.0, help="timeout por requisicao (s)")
    ap.add_argument("--big-mb", type=int, default=10,
                    help="tamanho dos testes grandes em MB (o CGI le blocos de ate 100MB; use 100 p/ stress)")
    ap.add_argument("--only", help="rodar so testes cujo nome contenha este texto")
    a = ap.parse_args()

    ctx = Ctx(a)
    try:
        socket.create_connection((a.host, a.port), timeout=3).close()
    except OSError as e:
        print("ERRO: nao consegui conectar em %s:%d (%s). O servidor esta rodando?"
              % (a.host, a.port, e))
        return 2

    tests = []
    if a.suite in ("all", "config"):
        tests += [("config", n, f) for n, f in CONFIG_TESTS]
    if a.suite in ("all", "cgi"):
        tests += [("cgi", n, f) for n, f in CGI_TESTS]
    ok = fail = skipped = 0
    causes = {}
    last = None
    for grp, name, fn in tests:
        if grp != last:
            print("\n== %s ==" % ("Config do subject" if grp == "config" else "CGI (cgi_tester) em " + a.path))
            last = grp
        if a.only and a.only.lower() not in name.lower():
            continue
        t0 = time.time()
        try:
            fn(ctx)
            ok += 1
            print("[ OK ] %-45s (%.2fs)" % (name, time.time() - t0))
        except Skip as e:
            skipped += 1
            print("[SKIP] %-45s %s" % (name, e))
        except Fail as e:
            fail += 1
            print("[FAIL] %-45s (%.2fs)" % (name, time.time() - t0))
            for ln in str(e).splitlines():
                print("       " + ln)
                if ln.strip().startswith("->"):
                    causes.setdefault(ln.strip(), []).append(name)
        except (ConnectionError, OSError) as e:
            fail += 1
            print("[FAIL] %-45s (%.2fs)" % (name, time.time() - t0))
            print("       erro de conexao: %s\n       -> o servidor derrubou a conexao "
                  "(crash, limite de body/client_max_body_size, timeout interno)." % e)
    if causes:
        print("\n=== Resumo das causas provaveis ===")
        for c, names in causes.items():
            print("* %s\n    (afeta %d teste(s))" % (c.lstrip("-> ").strip(), len(names)))
    print("\nResultado: %d ok, %d falhas, %d ignorados" % (ok, fail, skipped))
    return 1 if fail else 0


if __name__ == "__main__":
    sys.exit(main())