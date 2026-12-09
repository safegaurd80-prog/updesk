# @LAYER: 서비스 | @PORT: 21120·21121 | @ROLE: UP-Desk 기사 계정 판단 — 비밀번호 규칙·해시(scrypt) · 로그인(틀림 10번 = 15분 잠금 · 한 계정 한 PC · 증표 발급) · 살아 있음 신호(3분 없으면 로그아웃) · 로그아웃 · NEXUS 관리(만들기·비밀번호·끊기·다시 허용·로그인 풀기) | @KEY: TechAccounts
"""2026-12-09 강규진 주임(대표님 피드백) — 그림 docs/preview/nexus_UP-Desk_기사계정로그인_스케치_20261209.html ·
docs/preview/nexus_UP-Desk_기사용_켤때로그인창_20261209.html.

비밀번호·증표는 원래 글자로 저장하지 않는다(해시만) · 기록에도 남기지 않는다.
기사용 프로그램(원본 RustDesk 로그인 창)과의 약속:
  POST /api/login {username, password, id, uuid, ...} → {"type":"access_token","access_token":…,"user":{…}} · 실패 = {"error": 글}
  POST /api/currentUser (Authorization: Bearer 증표) → 사용자 dict · 끝난 증표 = 401
  POST /api/logout (Bearer) → {}
"""
import hashlib
import hmac
import re
import secrets

ALIVE = 180            # 이 초 동안 살아 있음 신호가 없으면 로그아웃(PC 가 꺼진 것으로 본다)
MAX_AGE = 86400        # 증표는 길어도 하루
MAX_FAIL = 10          # 비밀번호 10번 틀리면
LOCK_SECS = 900        #   15분 잠금
MAX_ACCOUNTS = 1000    # 실수로 끝없이 만들지 않게
ACC_ID_RE = re.compile(r"^[A-Za-z0-9_.-]{2,30}$")
PC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,30}$")
ORG_RE = re.compile(r"^[0-9A-Za-z가-힣 ._()-]{1,20}$")
TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")   # secrets.token_urlsafe(32) 모양
BY_RE = re.compile(r"^[\w.@+:\- ]{1,80}$")
MEMO_MAX = 40
PW_MIN, PW_MAX = 8, 64
COMMON = {"password", "password1", "12345678", "123456789", "1234567890", "qwerty123", "qwer1234",
          "asdf1234", "abcd1234", "1q2w3e4r", "1q2w3e4r5t", "11111111", "00000000", "a1234567", "uhdpro123"}
SCRYPT = (2 ** 14, 8, 1)   # 기사 수십 명 · 로그인 하루 몇 번 — 한 번에 약 16MB·수십 ms

MSG = {
    "bad": "아이디 또는 비밀번호가 맞지 않습니다.",
    "cut": "사용이 중지된 계정입니다. UHDPRO 본사로 문의해 주세요.",
    "locked": "비밀번호를 여러 번 틀려 잠시 막혔습니다. 15분 뒤 다시 해 주세요.",
    "busy": "이 계정은 다른 PC 에서 사용 중입니다. 그 PC 에서 프로그램을 닫은 뒤 다시 로그인해 주세요.",
    "request": "로그인 요청이 올바르지 않습니다. 프로그램을 다시 켜 주세요.",
    "session": "로그인이 끝났습니다. 다시 로그인해 주세요.",
}
# 없는 아이디도 같은 시간이 걸리게(아이디가 있는지 시간으로 알아내지 못하게)
_DUMMY = None


def hash_pw(pw):
    salt = secrets.token_bytes(16)
    n, r, p = SCRYPT
    h = hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${salt.hex()}${h.hex()}"


def check_pw(pw, stored):
    try:
        kind, n, r, p, salt, want = stored.split("$")
        if kind != "scrypt":
            return False
        got = hashlib.scrypt(pw.encode("utf-8"), salt=bytes.fromhex(salt), n=int(n), r=int(r), p=int(p), dklen=32)
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(got.hex(), want)


def _dummy_hash():
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_pw(secrets.token_urlsafe(12))
    return _DUMMY


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def password_problem(pw, acc_id):
    """비밀번호 규칙 — 문제 없으면 None, 있으면 화면에 그대로 보일 한 줄."""
    if not isinstance(pw, str) or not (PW_MIN <= len(pw) <= PW_MAX):
        return f"비밀번호는 {PW_MIN}~{PW_MAX}자로 해 주세요."
    if not all(33 <= ord(ch) <= 126 for ch in pw):
        return "비밀번호는 영문·숫자·기호만 쓸 수 있습니다(빈칸·한글 안 됨)."
    if not (any(ch.isalpha() for ch in pw) and any(ch.isdigit() for ch in pw)):
        return "비밀번호에 영문과 숫자를 섞어 주세요."
    if isinstance(acc_id, str) and acc_id and acc_id.lower() in pw.lower():
        return "아이디가 들어간 비밀번호는 쓸 수 없습니다."
    if pw.lower() in COMMON or len(set(pw)) <= 2:
        return "너무 쉬운 비밀번호입니다. 다른 것으로 해 주세요."
    return None


def _memo_ok(v):
    return isinstance(v, str) and len(v) <= MEMO_MAX and not any(ord(c) < 32 or c in "<>" for c in v)


def bearer(headers):
    """Authorization: Bearer <증표> → 증표(모양 맞을 때만) · 아니면 None."""
    v = (headers.get("Authorization") or "") if headers else ""
    if not v.startswith("Bearer "):
        return None
    t = v[7:].strip()
    return t if TOKEN_RE.match(t) else None


class TechAccounts:
    def __init__(self, repo):
        self.repo = repo

    # ── 기사용 프로그램(인터넷 입구 /api/*) ──
    def login(self, body, now):
        """(HTTP 상태, 답). 실패도 200 + {"error"} — 원본 로그인 창이 그 글을 그대로 보여 준다."""
        if not isinstance(body, dict):
            return 400, {"error": MSG["request"]}
        user, pw, pc = body.get("username"), body.get("password"), body.get("id")
        if not (isinstance(user, str) and ACC_ID_RE.match(user) and isinstance(pw, str) and 0 < len(pw) <= PW_MAX
                and isinstance(pc, str) and PC_ID_RE.match(pc)):
            return 200, {"error": MSG["bad"] if isinstance(pc, str) and PC_ID_RE.match(pc) else MSG["request"]}
        acc = self.repo.get(user)
        if acc is None:
            check_pw(pw, _dummy_hash())
            return 200, {"error": MSG["bad"]}
        if acc["locked_until"] > now:
            return 200, {"error": MSG["locked"]}
        if not check_pw(pw, acc["pw_hash"]):
            self.repo.note_fail(acc["id"], now, MAX_FAIL, LOCK_SECS)
            return 200, {"error": MSG["bad"]}
        if acc["state"] != "active":
            return 200, {"error": MSG["cut"]}
        token = secrets.token_urlsafe(32)
        if self.repo.login(acc["id"], pc, token_hash(token), now, ALIVE) == "busy":
            return 200, {"error": MSG["busy"]}
        return 200, {"type": "access_token", "access_token": token, "user": self._user(acc)}

    def current_user(self, token, now):
        """살아 있음 신호(1분마다) — 살아 있으면 사용자 dict, 아니면 401(프로그램이 로그아웃 → 로그인 창)."""
        if token is None:
            return 401, {"error": MSG["session"]}
        r = self.repo.touch(token_hash(token), now, ALIVE, MAX_AGE)
        if isinstance(r, str):
            return 401, {"error": MSG["cut"] if r == "cut" else MSG["session"]}
        return 200, self._user(r)

    def logout(self, token, now):
        if token is not None:
            self.repo.end(token_hash(token), now, "logout")
        return 200, {}

    @staticmethod
    def _user(acc):
        # 프로그램 화면에 보일 이름 = 아이디(메모·소속은 본사 화면에만)
        return {"name": acc["id"], "display_name": acc["id"], "status": 1, "is_admin": False}

    # ── NEXUS 관리(서버 PC 안 관리 통로로만) ──
    def admin_list(self, now):
        out = []
        for r in self.repo.list(now, ALIVE):
            out.append({"id": r["id"], "org": r["org"], "memo": r["memo"], "state": r["state"],
                        "created_at": r["created_at"], "created_by": r["created_by"],
                        "cut_at": r["cut_at"], "cut_by": r["cut_by"], "last_login_at": r["last_login_at"],
                        "locked": r["locked_until"] > now, "live_pc": r["live_pc"] or ""})
        return out

    def admin_next_id(self):
        return f"UHD{self.repo.next_seq()}"

    def admin_add(self, acc_id, pw, org, memo, by, now):
        """(상태, 화면 글). 상태 = ok · exists · weak · limit · bad_request."""
        if not (isinstance(acc_id, str) and ACC_ID_RE.match(acc_id) and isinstance(org, str) and ORG_RE.match(org)
                and _memo_ok(memo) and isinstance(by, str) and BY_RE.match(by)):
            return "bad_request", "아이디(영문·숫자 2~30자)·소속·메모를 확인해 주세요."
        problem = password_problem(pw, acc_id)
        if problem:
            return "weak", problem
        if self.repo.count() >= MAX_ACCOUNTS:
            return "limit", f"기사 계정은 {MAX_ACCOUNTS}개까지 만들 수 있습니다."
        if not self.repo.add(acc_id, hash_pw(pw), org, memo, by, now):
            return "exists", "이미 쓰는 아이디입니다."
        return "ok", ""

    def admin_password(self, acc_id, pw, by, now):
        if not (isinstance(acc_id, str) and ACC_ID_RE.match(acc_id) and isinstance(by, str) and BY_RE.match(by)):
            return "bad_request", ""
        problem = password_problem(pw, acc_id)
        if problem:
            return "weak", problem
        if not self.repo.set_password(acc_id, hash_pw(pw), now):
            return "not_found", ""
        return "ok", ""

    def admin_set(self, action, target, org, by, now):
        """끊기 = 한 계정 또는 소속 통째 · 다시 허용·로그인 풀기 = 한 계정만. (상태, 바뀐 수). 두 번 눌러도 ok."""
        if action not in ("cut", "restore", "kick") or not (isinstance(by, str) and BY_RE.match(by)):
            return "bad_request", 0
        one = isinstance(target, str) and bool(ACC_ID_RE.match(target))
        many = isinstance(org, str) and bool(ORG_RE.match(org))
        if (target is not None and not one) or (org is not None and not many) or one == many \
                or (action != "cut" and not one):
            return "bad_request", 0
        if not self.repo.exists(acc_id=target if one else None, org=org if many else None):
            return "not_found", 0
        if action == "restore":
            return "ok", self.repo.restore(target)
        if action == "kick":
            return "ok", self.repo.kick(target, now)
        return "ok", self.repo.cut(by, now, acc_id=target if one else None, org=org if many else None)
