# @LAYER: 컨트롤러 | @PORT: 21121(서버 PC 안에서만) | @ROLE: UP-Desk 새 PC 승인 관리 통로 — NEXUS(:8002)만 부른다 · 대기·승인됨·만료·거절 목록/숫자 · 승인·거절·취소 · 기사 계정 목록·다음 번호·만들기·비밀번호·끊기·다시 허용·로그인 풀기(12/09) · 공유 열쇠(ADMIN_TOKEN) 맞아야 통과 | @KEY: make_admin_handler(service, token, accounts)
"""2026-12-03 강규진 주임 "NEXUS에 원격지원 승인 기능 추가해서 진행" — 기사 프로그램 승인 탭 대신 NEXUS 관리 화면.

공개 안 함: docker-compose 가 127.0.0.1:21121 로만 내보내고, Cloudflare 문(updesk.uhdpro.net)은 21120 만 연다.
그래도 같은 PC 의 다른 프로그램이 부를 수 있으니 공유 열쇠(ADMIN_TOKEN, 32자 이상)를 본다. 열쇠가 없으면 이 통로는 아예 안 켠다.
기록에는 경로·결과만 — 열쇠·본문(비밀번호 포함)은 남기지 않는다.
"""
import hmac
import json
import re
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

from approval_service import ACTIONS, ID_RE

ACCOUNT_POSTS = ("/admin/tech/account/add", "/admin/tech/account/password", "/admin/tech/account/set")

MAX_BODY = 1024
LIST_FILTERS = ("pending", "approved", "expired", "rejected")
BY_RE = re.compile(r"^[\w.@+\- ]{1,60}$")


def make_admin_handler(service, token, accounts=None):
    want = token.encode()

    class AdminHandler(BaseHTTPRequestHandler):
        server_version = "updesk-approval-admin"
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

        def _authed(self):
            got = (self.headers.get("X-Admin-Token") or "").encode()
            return hmac.compare_digest(got, want)

        def _run(self, fn):
            if not self._authed():
                return self._send(401, {"state": "unauthorized"})
            try:
                code, out = fn()
            except Exception as e:  # 안쪽 상세는 서버 기록에만
                print("updesk admin error", self.path.split("?", 1)[0], type(e).__name__, file=sys.stderr)
                traceback.print_exc(limit=3)
                return self._send(500, {"state": "error"})
            self._send(code, out)

        def do_GET(self):
            u = urlparse(self.path)
            now = int(time.time())
            if u.path == "/admin/summary":
                return self._run(lambda: (200, {"state": "ok", "counts": service.admin_summary(now)}))
            if accounts is not None and u.path == "/admin/tech/accounts":
                return self._run(lambda: (200, {"state": "ok", "items": accounts.admin_list(now),
                                                "next_id": accounts.admin_next_id()}))
            if u.path == "/admin/list":
                flt = (parse_qs(u.query).get("filter") or [""])[0]
                if flt not in LIST_FILTERS:
                    return self._run(lambda: (400, {"state": "bad_request"}))
                return self._run(lambda: (200, {"state": "ok", "items": service.admin_list(flt, now)}))
            self._send(404, {"state": "not_found"})

        def _body(self):
            """(본문 dict | None, 오류 답). 크기·모양이 틀리면 본문 None."""
            try:
                n = int(self.headers.get("Content-Length", ""))
            except ValueError:
                return None, (411, {"state": "bad_request"})
            if n < 0 or n > MAX_BODY:
                return None, (413, {"state": "bad_request"})
            try:
                b = json.loads(self.rfile.read(n).decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return None, (400, {"state": "bad_request"})
            if not isinstance(b, dict) or not isinstance(b.get("by"), str) or not BY_RE.match(b["by"]):
                return None, (400, {"state": "bad_request"})
            return b, None

        def do_POST(self):
            if self.path != "/admin/decide" and (accounts is None or self.path not in ACCOUNT_POSTS):
                return self._send(404, {"state": "not_found"})

            def work():
                b, err = self._body()
                if err:
                    return err
                now, by = int(time.time()), "nexus:" + b["by"]
                if self.path == "/admin/decide":
                    if set(b) != {"action", "target", "by"}:
                        return 400, {"state": "bad_request"}
                    action, target = b["action"], b["target"]
                    if action not in ACTIONS or not isinstance(target, str) or not ID_RE.match(target):
                        return 400, {"state": "bad_request"}
                    return 200, {"state": service.decide(action, target, by, now)}
                if self.path == "/admin/tech/account/add":
                    if set(b) != {"id", "password", "org", "memo", "by"}:
                        return 400, {"state": "bad_request"}
                    st, msg = accounts.admin_add(b["id"], b["password"], b["org"], b["memo"], by, now)
                    return (400 if st == "bad_request" else 200), {"state": st, "message": msg}
                if self.path == "/admin/tech/account/password":
                    if set(b) != {"id", "password", "by"}:
                        return 400, {"state": "bad_request"}
                    st, msg = accounts.admin_password(b["id"], b["password"], by, now)
                    return (400 if st == "bad_request" else 200), {"state": st, "message": msg}
                if not ({"action", "by"} <= set(b) <= {"action", "target", "org", "by"}):
                    return 400, {"state": "bad_request"}
                st, n = accounts.admin_set(b["action"], b.get("target"), b.get("org"), by, now)
                return (400 if st == "bad_request" else 200), {"state": st, "count": n}
            self._run(work)

        def log_message(self, fmt, *args):
            print("admin %s" % (fmt % args), file=sys.stderr)

    return AdminHandler
