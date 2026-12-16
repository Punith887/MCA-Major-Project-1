#!/usr/bin/env bash
set -eu
for cpu in .15 .35; do
 echo "CPU $cpu"
sudo docker run -i --rm --network none --pull never --user 0:10001 --read-only --tmpfs /run/broker --cpus "$cpu" --memory 48m --pids-limit 16 --entrypoint python mca-major-project-1-docker-stats:validation-74cced5 - <<'PY'
import socketserver,http.server,threading,subprocess,time
class H(http.server.BaseHTTPRequestHandler):
 def log_request(self,*a):pass
 def do_GET(self):
  assert self.path=="/health"
  self.send_response(200);self.end_headers();self.wfile.write(b'{"ok":true}')
s=socketserver.UnixStreamServer('/run/broker/stats.sock',H)
threading.Thread(target=s.serve_forever,daemon=True).start()
def work():
 while True:
  time.sleep(.1)
  sum(range(300000))
threading.Thread(target=work,daemon=True).start()
for args in [['probe.py','broker']]*3:
 t=time.monotonic()
 try: r=subprocess.run(['python',*args],timeout=5,stderr=subprocess.DEVNULL).returncode
 except subprocess.TimeoutExpired:r='TIMEOUT'
 print(args[0],r,round(time.monotonic()-t,2))
PY
done
