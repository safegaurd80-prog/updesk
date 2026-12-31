# @LAYER: 서비스(바깥 부르기) | @PORT: 21120 → NEXUS :8002 /internal/updesk/verify (서버 PC 안) | @ROLE: UPRO-D(기사) 로그인 때 NEXUS 에 "이 아이디·비밀번호가 맞나·관리자/협력사인가·상태는" 만 묻는다 — 표준 라이브러리 · 3초 · 못 물으면 None(로그인 거절) | @KEY: NexusVerify.verify(username, password)
"""2026-12-10 강규진 주임 — 기사용 = 각자의 NEXUS 아이디·비밀번호. 비밀번호 확인은 NEXUS 한 곳(bcrypt)에서만 한다.
이 파일은 비밀번호를 저장하거나 기록하지 않는다(넘기기만). 공유 열쇠 = 환경변수 ADMIN_TOKEN(관리 통로와 같은 열쇠).
주소 = 환경변수 NEXUS_VERIFY_URL(예: http://host.docker.internal:8002/internal/updesk/verify) · 없으면 로그인 꺼짐.
"""
import json
import re
import urllib.error
import urllib.request

TIMEOUT = 6   # 12/23 — NEXUS 가 처음 로그인 때 등록증을 최대 2초 읽는다(bcrypt 포함 여유)
KINDS = ("admin", "partner", "none")
STATUSES = ("active", "pending", "suspended", "rejected")
_URL_RE = re.compile(r"^http://[A-Za-z0-9.-]{1,64}(:[0-9]{2,5})?/internal/updesk/verify$")
_NAME_MAX = 60
_COMPANY_RE = re.compile(r"^[0-9a-f]{16}$")   # 사업자번호 해시 앞 16자(번호 자체는 오지 않는다)
BIZ_STATES = ("ok", "manual", "reading", "unreadable", "no_file", "")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # 다른 곳으로 넘기면 따라가지 않는다(열쇠·비밀번호가 새지 않게)
        return None


class NexusVerify:
    def __init__(self, url, token):
        self.ok = bool(url) and bool(_URL_RE.match(url)) and isinstance(token, str) and len(token) >= 32
        self.url, self.token = url, token
        self._open = urllib.request.build_opener(_NoRedirect, urllib.request.ProxyHandler({})).open

    def verify(self, username, password):
        """{"ok": True, "member_id", "username", "name", "kind", "status", "company", "biz"} · {"ok": False}(틀림) · None(못 물음)."""
        if not self.ok:
            return None
        data = json.dumps({"username": username, "password": password}).encode("utf-8")
        req = urllib.request.Request(self.url, data=data, method="POST",
                                     headers={"Content-Type": "application/json", "X-Admin-Token": self.token})
        try:
            with self._open(req, timeout=TIMEOUT) as r:
                if r.status != 200:
                    return None
                out = json.loads(r.read(4096).decode("utf-8"))
        except (urllib.error.URLError, OSError, ValueError, UnicodeDecodeError):
            return None
        return _clean(out)


def _clean(out):
    """아는 칸·아는 값만 통과(모양이 틀리면 None = 못 물은 것으로)."""
    if not isinstance(out, dict) or not isinstance(out.get("ok"), bool):
        return None
    if not out["ok"]:
        return {"ok": False}
    mid, user, name = out.get("member_id"), out.get("username"), out.get("name") or ""
    kind, status = out.get("kind"), out.get("status")
    if not (isinstance(mid, int) and not isinstance(mid, bool) and mid > 0 and isinstance(user, str)
            and 0 < len(user) <= _NAME_MAX and isinstance(name, str) and kind in KINDS and status in STATUSES):
        return None
    company, biz = out.get("company"), out.get("biz", "")
    if company is not None and not (isinstance(company, str) and _COMPANY_RE.match(company)):
        return None
    if biz not in BIZ_STATES:
        return None
    name = "".join(ch for ch in name if ch.isprintable() and ch not in "<>")[:_NAME_MAX]
    return {"ok": True, "member_id": mid, "username": user, "name": name, "kind": kind, "status": status,
            "company": company or "", "biz": biz}
