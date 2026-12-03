# @LAYER: 서비스 | @PORT: 21120 | @ROLE: UP-Desk 새 PC 승인 판단 — 요청 모양 검사 → 중계 서버가 기억한 PC 고유 열쇠로 서명 확인 → 다시 보내기 막기 → 상태·요청·기사 목록·승인/거절/취소 · 끝나는 날 계산 | @KEY: handle(path, body, now)
"""고객·기사 프로그램(infra/rustdesk/client_patch/updesk_approval.rs)과의 약속을 지킨다.

서명 글 = "updesk-approval-v1\\n{경로}\\n{id}\\n{ts}\\n{nonce}\\n{요청 칸을 이름 순 k=v 로 & 이음}"
요청에 실려 온 pk 는 믿지 않는다 — 중계 서버 기기 목록의 pk 와 같아야 하고, 그 pk 로 서명을 확인한다.
2026-12-02 강규진 주임 승인(대표님 동의) · 스케치 docs/HANDOVER/스케치_UP-Desk_새PC승인_20261130.md 6-7.
"""
import calendar
import re
from datetime import datetime, timezone

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PERIODS = (1, 3, 6, 12)
FILTERS = ("pending", "approved", "expired")
ACTIONS = ("approve", "reject", "cancel")
SKEW = 900                  # PC 시계가 15분까지 틀려도 받는다
PENDING_CAP = 500           # 남이 대기 줄을 마구 늘리는 것 막기
PENDING_DAYS = 7            # 7일 지난 대기 줄은 치운다
LIST_LIMIT = 300
ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,30}$")
HEX = {"nonce": 32, "pk": 64, "sig": 128}
BASE = ("id", "ts", "nonce", "pk", "sig")
EXTRA = {
    "/v1/status": (),
    "/v1/request": ("period_months",),
    "/v1/tech/list": ("filter",),
    "/v1/tech/decide": ("action", "target"),
}


def add_months(ts, months):
    d = datetime.fromtimestamp(ts, timezone.utc)
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    return int(d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1])).timestamp())


def canonical(extra):
    return "&".join(f"{k}={v}" for k, v in sorted(extra.items()))


def message(path, pc_id, ts, nonce, extra):
    return f"updesk-approval-v1\n{path}\n{pc_id}\n{ts}\n{nonce}\n{canonical(extra)}".encode()


def _is_hex(v, n):
    return isinstance(v, str) and len(v) == n and all(c in "0123456789abcdef" for c in v)


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _extra_ok(path, ex):
    if path == "/v1/request":
        return _is_int(ex["period_months"]) and ex["period_months"] in PERIODS
    if path == "/v1/tech/list":
        return ex["filter"] in FILTERS
    if path == "/v1/tech/decide":
        return ex["action"] in ACTIONS and isinstance(ex["target"], str) and bool(ID_RE.match(ex["target"]))
    return True


def _bad(path):
    return 400, {"state": "bad_request"}


class Service:
    def __init__(self, repo):
        self.repo = repo

    def handle(self, path, body, now):
        """(HTTP 상태, 답 dict). 모양이 틀리면 400, 서명이 틀리면 key_mismatch."""
        if path not in EXTRA:
            return 404, {"state": "not_found"}
        if not isinstance(body, dict) or set(body) != set(BASE) | set(EXTRA[path]):
            return _bad(path)
        pc_id, ts = body["id"], body["ts"]
        if not (isinstance(pc_id, str) and ID_RE.match(pc_id) and _is_int(ts)):
            return _bad(path)
        if not all(_is_hex(body[k], n) for k, n in HEX.items()):
            return _bad(path)
        extra = {k: body[k] for k in EXTRA[path]}
        if not _extra_ok(path, extra) or abs(now - ts) > SKEW:
            return _bad(path)
        pk = self.repo.hbbs_pk(pc_id)
        if pk is None or pk.hex() != body["pk"] or not self._verify(pk, body, path, extra):
            return 200, {"state": "key_mismatch"}
        if not self.repo.use_nonce(body["nonce"], now):
            return _bad(path)
        if path == "/v1/status":
            return 200, self.status(pc_id, now)
        if path == "/v1/request":
            return 200, self.request(pc_id, extra["period_months"], now)
        tech = self.repo.tech_get(pc_id)
        if tech is None:
            return 200, {"state": "unregistered"}
        if tech["pk_hex"] != body["pk"]:
            return 200, {"state": "key_mismatch"}
        self.repo.tech_touch(pc_id, now)
        if path == "/v1/tech/list":
            return 200, self.tech_list(extra["filter"], now)
        return 200, {"state": self.decide(extra["action"], extra["target"], pc_id, now)}

    @staticmethod
    def _verify(pk, body, path, extra):
        try:
            Ed25519PublicKey.from_public_bytes(pk).verify(
                bytes.fromhex(body["sig"]), message(path, body["id"], body["ts"], body["nonce"], extra))
            return True
        except (InvalidSignature, ValueError):
            return False

    def status(self, pc_id, now):
        r = self.repo.get(pc_id)
        if r is None or r["state"] == "cancelled":
            return {"state": "none"}
        st = r["state"]
        if st == "approved" and r["expires_at"] <= now:
            st = "expired"
        out = {"state": st, "period_months": r["period_months"]}
        if st in ("approved", "expired"):
            out["expires_at"] = r["expires_at"]
        return out

    def request(self, pc_id, period, now):
        cur = self.status(pc_id, now)["state"]
        if cur not in ("pending", "approved"):
            self.repo.purge_pending(now - PENDING_DAYS * 86400)
            if self.repo.pending_count() >= PENDING_CAP:
                return {"state": "bad_request"}
            self.repo.put_request(pc_id, period, now)
        return self.status(pc_id, now)

    def tech_list(self, flt, now):
        self.repo.purge_pending(now - PENDING_DAYS * 86400)
        items = [{"id": r["id"], "period_months": r["period_months"], "first_seen": r["requested_at"],
                  "approved_at": r["decided_at"] if r["state"] == "approved" else 0,
                  "expires_at": r["expires_at"]}
                 for r in self.repo.list(flt, now, LIST_LIMIT)]
        return {"state": "ok", "items": items}

    # ── NEXUS 관리 화면(서버 PC 안 관리 통로 approval_admin_http 로만) ──
    def admin_summary(self, now):
        self.repo.purge_pending(now - PENDING_DAYS * 86400)
        return self.repo.counts(now)

    def admin_list(self, flt, now):
        self.repo.purge_pending(now - PENDING_DAYS * 86400)
        return [{"id": r["id"], "period_months": r["period_months"], "requested_at": r["requested_at"],
                 "decided_at": r["decided_at"], "expires_at": r["expires_at"], "decided_by": r["decided_by"]}
                for r in self.repo.list(flt, now, LIST_LIMIT)]

    def decide(self, action, target, by, now):
        """같은 결정을 두 번 눌러도 결과는 같다(이미 그 상태면 ok)."""
        r = self.repo.get(target)
        if r is None:
            return "not_found"
        if action == "approve":
            if r["state"] == "approved" and r["expires_at"] > now:
                return "ok"
            ok = r["state"] == "pending" and self.repo.approve(
                target, add_months(now, r["period_months"]), by, now)
        elif action == "reject":
            if r["state"] == "rejected":
                return "ok"
            ok = self.repo.set_state(target, "pending", "rejected", by, now)
        else:
            if r["state"] == "cancelled":
                return "ok"
            ok = self.repo.set_state(target, "approved", "cancelled", by, now)
        return "ok" if ok else "not_found"
