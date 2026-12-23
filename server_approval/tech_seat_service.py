# @LAYER: 서비스 | @PORT: 21120·21121 | @ROLE: UPRO-D(기사) 원격 자리 판단 — 협력사 다 합쳐 N자리 · 다 차면 대기 번호 · 차례 3분 · 한 계정 동시 1대 · 계속 이어가기(15분 뒤·1분마다·10초) 응답이 끊기면 자리 회수 · 첫 원격에 6개월 시작 · 관리자는 자리 없이 통과 · NEXUS 화면(사용 중·대기·자리 비우기) | @KEY: TechSeats
"""2026-12-10 강규진 주임(김주하 대표님 회의) — 결정 = docs/HANDOVER/결정_UPRO-D_다시구현_20261210.md.

★ 무료판 시간 값은 아래 한 곳에만 둔다 — 유료판에서 계속 이어가기를 끌 때 여기만 바꾼다(대표님 12/10 의도).
기사 프로그램 약속(전부 POST · Authorization: Bearer 로그인 증표 · 본문 없음):
  /api/updesk/seat/acquire → {"state": granted|queued|offered|busy, "position"?, "left"?, "ask_first"?, "ask_every"?, "answer"?}
  /api/updesk/seat/state   → 대기 중 5초마다 · 같은 모양
  /api/updesk/seat/accept  → 차례 창 [연결]
  /api/updesk/seat/leave   → 대기 취소·차례 창 [취소]
  /api/updesk/seat/renew   → 계속 이어가기 [승인] → {"state": ok|gone}
  /api/updesk/seat/release → 원격 끝
로그인이 끝났으면(401) 모두 {"state":"login","error":글}.
"""
import os

from tech_account_service import ALIVE, add_months, token_hash

SEATS = 10           # 협력사가 다 합쳐 동시에 원격할 수 있는 자리
OFFER = 180          # 차례가 오면 "연결하시겠습니까?" 에 답할 시간(3분)
ASK_FIRST = 900      # 원격 연결 뒤 처음 "계속 이어가시겠습니까?" 까지(15분 — 12/18 강규진 주임 · 무료판 15분 지원)
ASK_EVERY = 60       # [승인] 뒤 다음 물음까지(1분)
ANSWER = 10          # 물음에 답할 시간(10초) — 지나면 프로그램이 원격을 끝내고 자리를 반납한다
SLACK = 20           # 서버가 자리를 회수하기 전 네트워크 여유(프로그램이 반납을 못 보낸 경우에만 쓰임)
CONNECT_GRACE = 120  # 15분은 원격 화면이 뜬 뒤부터 센다(12/22 강규진 주임) — 화면이 이보다 늦게 떠도 이 시각부터는 센다
QUEUE_ALIVE = 30     # 대기 중 프로그램은 5초마다 묻는다 — 30초 넘게 안 물으면(창 닫음·PC 꺼짐) 대기에서 뺀다


COMPANY_MSG = {   # 12/23 강규진 주임 — 같은 사업자번호(회사)는 동시에 1명만 · 누가 쓰는지는 알려 주지 않는다
    "company_busy": "같은 회사의 다른 아이디가 원격 중입니다. 그 원격이 끝난 뒤 연결해 주세요.",
    "company_wait": "같은 회사의 다른 아이디가 원격 순서를 기다리는 중입니다. 그 원격이 끝난 뒤 연결해 주세요.",
}


def _seats():
    """시험 때만 자리 수를 낮춘다(예: UPDESK_TECH_SEATS=2) · 1~100 밖이면 기본값."""
    try:
        n = int(os.environ.get("UPDESK_TECH_SEATS", SEATS))
    except ValueError:
        return SEATS
    return n if 1 <= n <= 100 else SEATS


class TechSeats:
    def __init__(self, repo, accounts):
        self.repo, self.accounts = repo, accounts
        self.p = {"seats": _seats(), "offer": OFFER, "queue_alive": QUEUE_ALIVE, "alive": ALIVE,
                  "first": ASK_FIRST + CONNECT_GRACE + ANSWER + SLACK}

    def _who(self, token, now):
        """(회원 dict, 증표 해시) 또는 (None, 401 답)."""
        s, member = self.accounts.session(token, now)
        if s is None:
            return None, (401, {"state": "login", "error": member})
        return member, token_hash(token)

    def _out(self, st, val):
        out = {"state": st}
        if st == "queued":
            out["position"] = val
        elif st == "offered":
            out["left"] = val
        elif st == "granted":
            out.update(ask_first=ASK_FIRST, ask_every=ASK_EVERY, answer=ANSWER, connect_grace=CONNECT_GRACE)
        elif st == "busy":
            out["error"] = "이미 원격 중입니다. 지금 원격을 끝낸 뒤 연결해 주세요."
        elif st in COMPANY_MSG:   # 관리자용 프로그램은 busy 의 글을 그대로 보여 준다(새 판 불필요)
            out = {"state": "busy", "error": COMPANY_MSG[st]}
        return out

    def _granted(self, member, now):
        """자리를 받은 순간 — 협력사 첫 원격이면 6개월 시작(두 번째부터는 그대로)."""
        if member["kind"] == "partner" and not member["first_remote_at"]:
            self.accounts.repo.start_period(member["member_id"], now, add_months(now))

    def handle(self, path, token, now):
        """기사 프로그램 자리 입구 하나로 — (HTTP 상태, 답)."""
        member, th = self._who(token, now)
        if member is None:
            return th
        if member["kind"] == "admin":   # 관리자 = 자리·대기·계속 이어가기 없음
            if path in ("acquire", "state", "accept"):
                return 200, {"state": "granted", "admin": True}
            return 200, {"state": "ok"}
        mid = member["member_id"]
        if path == "acquire":
            st, val = self.repo.acquire(mid, th, now, self.p, member.get("company") or "")
        elif path == "state":
            st, val = self.repo.poll(mid, th, now, self.p)
        elif path == "accept":
            st, val = self.repo.accept(mid, th, now, self.p)
        elif path == "leave":
            self.repo.leave(mid, th, now, self.p)
            return 200, {"state": "ok"}
        elif path == "renew":
            ok = self.repo.renew(mid, th, now, now + ASK_EVERY + ANSWER + SLACK, self.p)
            return 200, {"state": "ok" if ok else "gone"}
        elif path == "release":
            self.repo.release(mid, th, now, self.p)
            return 200, {"state": "ok"}
        else:
            return 404, {"state": "not_found"}
        if st == "granted":
            self._granted(member, now)
        return 200, self._out(st, val)

    def forget(self, token, now):
        """로그아웃 때 — 그 증표의 자리·대기를 비운다(증표가 이미 끝났어도)."""
        if token is None:
            return
        mid = self.accounts.repo.member_of(token_hash(token))
        if mid is not None:
            self.repo.drop_member(mid, now, self.p)

    # ── NEXUS 관리 ──
    def admin_live(self, now):
        seats, queue = self.repo.live(now, self.p)
        return {"seats_max": self.p["seats"],
                "seats": [{"member_id": s["member_id"], "username": s["username"] or "", "name": s["name"] or "",
                           "acquired_at": s["acquired_at"], "renewed_at": s["renewed_at"]} for s in seats],
                "queue": [{"position": i + 1, "member_id": q["member_id"], "username": q["username"] or "",
                           "name": q["name"] or "", "joined_at": q["joined_at"], "offered": q["offered_at"] > 0}
                          for i, q in enumerate(queue)]}

    def admin_free(self, member_id, now):
        """[자리 비우기]·로그인 풀기 — 그 회원의 자리·대기를 뺀다."""
        return self.repo.drop_member(member_id, now, self.p)

