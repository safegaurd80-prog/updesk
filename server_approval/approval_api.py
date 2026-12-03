# @LAYER: 컨트롤러 | @PORT: 21120 | @ROLE: UP-Desk 새 PC 승인 창구 입구 — POST /v1/* 만 받아 판단(approval_service)에 넘긴다 · 크기·횟수 상한 · 기사 PC 등록 같은 관리 일은 입구 없음(approval_admin 명령만) | @KEY: main()
"""공개 이유: 고객 PC 가 인터넷 너머에서 승인을 요청해야 한다 → Cloudflare 문(updesk.uhdpro.net)으로 이 입구만 연다.
인증 = 요청마다 PC 고유 열쇠 서명(approval_service). 컨테이너 밖에는 127.0.0.1:21120 으로만 나간다(docker-compose).
기록에는 경로·결과·IP 만 남기고 요청 본문(서명·열쇠)은 남기지 않는다.
"""
import json
import os
import sys
import threading
import time
import traceback
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from approval_admin_http import make_admin_handler
from approval_repo import Repo
from approval_service import EXTRA, Service

MAX_BODY = 2048
RATE = 120          # IP 하나당 1분에 이 횟수까지
WINDOW = 60
MAX_IPS = 10000


class Limiter:
    def __init__(self):
        self.lock = threading.Lock()
        self.seen = {}

    def allow(self, ip, now):
        with self.lock:
            if len(self.seen) > MAX_IPS:
                self.seen.clear()
            q = self.seen.setdefault(ip, deque())
            while q and q[0] <= now - WINDOW:
                q.popleft()
            if len(q) >= RATE:
                return False
            q.append(now)
            return True


def make_handler(service, limiter):
    class Handler(BaseHTTPRequestHandler):
        server_version = "updesk-approval"
        sys_version = ""
        timeout = 10

        def _send(self, code, obj):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _ip(self):
            # Cloudflare 문 뒤에서만 닿는다(127.0.0.1 바인딩) → 그 문이 붙여 준 손님 IP 를 쓴다.
            h = getattr(self, "headers", None)
            return ((h.get("CF-Connecting-IP") if h else None) or self.client_address[0])[:64]

        def do_GET(self):
            if self.path == "/healthz":
                return self._send(200, {"ok": True})
            self._send(404, {"state": "not_found"})

        def do_POST(self):
            path = self.path.split("?", 1)[0]
            if path not in EXTRA:
                return self._send(404, {"state": "not_found"})
            if not limiter.allow(self._ip(), time.monotonic()):
                return self._send(429, {"state": "too_many"})
            try:
                n = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return self._send(411, {"state": "bad_request"})
            if n < 0 or n > MAX_BODY:
                return self._send(413, {"state": "bad_request"})
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return self._send(400, {"state": "bad_request"})
            try:
                code, out = service.handle(path, body, int(time.time()))
            except Exception as e:  # 안쪽 상세는 서버 기록에만 — 손님에게는 상태 한 마디
                print("updesk approval error", path, type(e).__name__, file=sys.stderr)
                traceback.print_exc(limit=3)
                return self._send(500, {"state": "error"})
            self._send(code, out)

        def log_message(self, fmt, *args):
            print("%s %s" % (self._ip(), fmt % args), file=sys.stderr)

    return Handler


def start_admin(service):
    """NEXUS 관리 통로(21121) — 공유 열쇠가 32자 이상일 때만 켠다(없으면 아예 안 연다)."""
    token = os.environ.get("ADMIN_TOKEN", "").strip()
    if len(token) < 32:
        print("updesk admin channel off (ADMIN_TOKEN not set)", file=sys.stderr)
        return None
    adm = ThreadingHTTPServer((os.environ.get("BIND", "0.0.0.0"), int(os.environ.get("ADMIN_PORT", "21121"))),
                              make_admin_handler(service, token))
    adm.daemon_threads = True
    threading.Thread(target=adm.serve_forever, daemon=True).start()
    print("updesk admin channel listening", adm.server_address, file=sys.stderr)
    return adm


def main():
    repo = Repo(os.environ.get("APPROVAL_DB", "/data/updesk_approval.sqlite3"),
                os.environ.get("HBBS_DB", "/data/db_v2.sqlite3"))
    repo.init()
    service = Service(repo)
    start_admin(service)
    srv = ThreadingHTTPServer((os.environ.get("BIND", "0.0.0.0"), int(os.environ.get("PORT", "21120"))),
                              make_handler(service, Limiter()))
    srv.daemon_threads = True
    print("updesk approval listening", srv.server_address, file=sys.stderr)
    srv.serve_forever()


if __name__ == "__main__":
    main()
