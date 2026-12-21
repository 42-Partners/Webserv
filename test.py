python3 -c '
import urllib.request

req = urllib.request.Request(
    "http://localhost:8080/directory/youpi.bla",
    data=b"",
    method="POST",
    headers={"Content-Length": "0"},
)
try:
    with urllib.request.urlopen(req, timeout=12) as resp:
        print("STATUS:", resp.status)
        print("BODY_LEN:", len(resp.read()))
except Exception as e:
    print("ERROR:", e)
'