# @LAYER: 서비스 | @PORT: 21120·21121 | @ROLE: UPRO-D(기사) 로그인 판단 — NEXUS 아이디·비밀번호 확인(NEXUS 에 묻기) · 틀림 10번 = 15분 잠금 · 승인 대기·정지·일반 회원 거절 · 한 계정 한 PC · 협력사 6개월(첫 원격부터) 끝나면 연장 요청 자동 접수 · 1분 신호(3분 없으면 로그아웃) · NEXUS 관리(연장 승인·거절·6개월 연장·로그인 풀기) | @KEY: TechAccounts
"""2026-12-10 강규진 주임(김주하 대표님 회의) — 결정 = docs/HANDOVER/결정_UPRO-D_다시구현_20261210.md.

비밀번호는 여기서 저장·기록하지 않는다(NEXUS 에 넘기기만) · 로그인 증표는 해시만 저장.
기사용 프로그램(원본 RustDesk 로그인 창)과의 약속:
  POST /api/login {username, password, id, uuid, ...} → {"type":"access_token","access_token":…,"user":{…}} · 실패 = {"error": 글}
  POST /api/currentUser (Authorization: Bearer 증표) → 사용자 dict · 끝난 증표 = 401(+ 까닭 글)
  POST /api/logout (Bearer) → {}
관리자(본사 관리자·홈페이지 관리자) = kind 'admin' — 자리·기간·계속 이어가기 없음. 협력사(사업자등록증 낸 총판·협력점·대리점) = 'partner'.
"""
import calendar
import datetime
import hashlib
import re
import secrets

ALIVE = 180            # 이 초 동안 살아 있음 신호가 없으면 로그아웃(PC 가 꺼진 것으로 본다)
MAX_AGE = 86400        # 증표는 길어도 하루
MAX_FAIL = 10          # 비밀번호 10번 틀리면
LOCK_SECS = 900        #   15분 잠금
PERIOD_MONTHS = 6      # 협력사 사용 기간 = 첫 원격부터 6개월 · 연장 승인 = 그날부터 6개월
KST = datetime.timezone(datetime.timedelta(hours=9))
USER_MAX, PW_MAX = 60, 128
PC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,30}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")   # secrets.token_urlsafe(32) 모양
BY_RE = re.compile(r"^[\w.@+:\- ]{1,80}$")

MSG = {
    "bad": "아이디 또는 비밀번호가 맞지 않습니다.",
    "locked": "비밀번호를 여러 번 틀려 잠시 막혔습니다. 15분 뒤 다시 해 주세요.",
    "busy": "이 계정은 다른 PC 에서 사용 중입니다. 그 PC 에서 프로그램을 닫은 뒤 다시 로그인해 주세요.",
    "pending": "가입 승인 대기 중입니다. 승인 후 사용할 수 있습니다.",
    "suspended": "정지된 계정입니다. UHDPRO 본사로 문의해 주세요.",
    "rejected": "가입이 거절된 계정입니다. UHDPRO 본사로 문의해 주세요.",
    "not_partner": "관리자용은 사업자등록증을 낸 총판·대리점·협력점 회원만 쓸 수 있습니다.",
    "expired": "사용 기간이 끝났습니다. 본사에 연장 요청이 접수되었습니다. 승인되면 다시 로그인해 주세요.",
    "refused": "연장 요청이 승인되지 않았습니다. UHDPRO 본사로 문의해 주세요.",
    "biz_check": "사업자등록증 확인 중입니다. 본사 확인 후 사용할 수 있습니다.",
    "unavailable": "지금 로그인을 확인할 수 없습니다. 잠시 뒤 다시 해 주세요.",
    "request": "로그인 요청이 올바르지 않습니다. 프로그램을 다시 켜 주세요.",
    "session": "로그인이 끝났습니다. 다시 로그인해 주세요.",
}


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def add_months(ts, months=PERIOD_MONTHS):
    """한국 시각 기준 달 더하기 — 없는 날(8/31 + 6달)은 그 달 마지막 날로 · 시각은 그대로."""
    d = datetime.datetime.fromtimestamp(ts, KST)
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return int(d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1])).timestamp())


def username_ok(u):
    return isinstance(u, str) and 0 < len(u) <= USER_MAX and all(ch.isprintable() and not ch.isspace() for ch in u)


def bearer(headers):
    """Authorization: Bearer <증표> → 증표(모양 맞을 때만) · 아니면 None."""
    v = (headers.get("Authorization") or "") if headers else ""
    if not v.startswith("Bearer "):
        return None
    t = v[7:].strip()
    return t if TOKEN_RE.match(t) else None


def expired(member, now):
    """협력사이면서 기간이 시작됐고 지났나(관리자·아직 원격 전 = 아님)."""
    return bool(member) and member["kind"] == "partner" and member["first_remote_at"] > 0 and now >= member["expires_at"]


class TechAccounts:
    def __init__(self, repo, verifier):
        self.repo, self.verifier = repo, verifier

    # ── 기사용 프로그램(인터넷 입구 /api/*) ──
    def login(self, body, now):
        """(HTTP 상태, 답). 실패도 200 + {"error"} — 원본 로그인 창이 그 글을 그대로 보여 준다."""
        if not isinstance(body, dict):
            return 400, {"error": MSG["request"]}
        user, pw, pc = body.get("username"), body.get("password"), body.get("id")
        if not (isinstance(pc, str) and PC_ID_RE.match(pc)):
            return 200, {"error": MSG["request"]}
        if not (username_ok(user) and isinstance(pw, str) and 0 < len(pw) <= PW_MAX):
            return 200, {"error": MSG["bad"]}
        if self.repo.locked_until(user) > now:
            return 200, {"error": MSG["locked"]}
        v = self.verifier.verify(user, pw)
        if v is None:
            return 200, {"error": MSG["unavailable"]}
        if not v["ok"]:
            self.repo.note_fail(user, now, MAX_FAIL, LOCK_SECS)
            return 200, {"error": MSG["bad"]}
        self.repo.clear_fail(user)
        if v["status"] != "active":
            return 200, {"error": MSG[v["status"]]}
        if v["kind"] not in ("admin", "partner"):
            return 200, {"error": MSG["not_partner"]}
        company = v.get("company", "") if v["kind"] == "partner" else ""
        self.repo.upsert(v["member_id"], v["username"], v["name"], v["kind"], now, company)
        if v["kind"] == "partner" and not company:
            # 12/23 강규진 주임 — 사업자번호를 못 읽은 협력사는 확인될 때까지 관리자용 막기(흐린 사진으로 회사당 1명 빠져나가기 방지)
            return 200, {"error": MSG["biz_check"]}
        member = self.repo.get(v["member_id"])
        if expired(member, now):
            self.repo.ask_renew(member["member_id"], now)
            return 200, {"error": MSG["refused" if member["renew_state"] == "refused" else "expired"]}
        token = secrets.token_urlsafe(32)
        if self.repo.login(member["member_id"], member["kind"], pc, token_hash(token), now, ALIVE) == "busy":
            return 200, {"error": MSG["busy"]}
        return 200, {"type": "access_token", "access_token": token, "user": self._user(member)}

    def session(self, token, now):
        """살아 있는 로그인이면 (로그인 dict, 회원 dict) · 아니면 (None, 까닭 글). 1분 신호를 겸한다."""
        if token is None:
            return None, MSG["session"]
        s = self.repo.touch(token_hash(token), now, ALIVE, MAX_AGE)
        if isinstance(s, str):
            return None, MSG["expired"] if s == "expired" else MSG["session"]
        member = self.repo.get(s["member_id"])
        if member is None:
            self.repo.end(token_hash(token), now, "unknown")
            return None, MSG["session"]
        if expired(member, now):
            self.repo.ask_renew(member["member_id"], now)
            self.repo.end(token_hash(token), now, "expired")
            return None, MSG["expired"]
        return s, member

    def current_user(self, token, now):
        """살아 있음 신호(1분마다) — 살아 있으면 사용자 dict, 아니면 401(프로그램이 로그아웃 → 로그인 창)."""
        s, member = self.session(token, now)
        if s is None:
            return 401, {"error": member}
        return 200, self._user(member)

    def logout(self, token, now):
        if token is not None:
            self.repo.end(token_hash(token), now, "logout")
        return 200, {}

    @staticmethod
    def _user(member):
        # 프로그램 화면에 보일 이름 = NEXUS 아이디
        return {"name": member["username"], "display_name": member["username"], "status": 1,
                "is_admin": member["kind"] == "admin"}

    # ── NEXUS 관리(서버 PC 안 관리 통로로만) ──
    def admin_members(self, now):
        out = []
        for m in self.repo.members():
            st = ("admin" if m["kind"] == "admin" else "not_started" if not m["first_remote_at"]
                  else m["renew_state"] or ("expired" if now >= m["expires_at"] else "active"))
            out.append({"member_id": m["member_id"], "username": m["username"], "name": m["name"], "kind": m["kind"],
                        "first_remote_at": m["first_remote_at"], "expires_at": m["expires_at"],
                        "renew_req_at": m["renew_req_at"], "renewed_at": m["renewed_at"], "renewed_by": m["renewed_by"],
                        "last_login_at": m["last_login_at"], "company": m.get("company") or "", "state": st})
        return out

    def admin_renew(self, member_id, by, now):
        """연장 승인·6개월 연장 — 새 만료 = (오늘과 지금 만료 중 늦은 날) + 6개월. (상태, 새 만료)."""
        m = self.repo.get(member_id)
        if m is None:
            return "not_found", 0
        if m["kind"] != "partner" or not m["first_remote_at"]:
            return "not_started", 0
        new = add_months(max(now, m["expires_at"]))
        self.repo.renew(member_id, new, by, now)
        return "ok", new

    def admin_refuse(self, member_id, by, now):
        if self.repo.get(member_id) is None:
            return "not_found"
        return "ok" if self.repo.refuse_renew(member_id, by, now) else "no_request"

    def admin_kick(self, member_id, now):
        if self.repo.get(member_id) is None:
            return "not_found", 0
        return "ok", self.repo.end_member(member_id, now, "kick")
