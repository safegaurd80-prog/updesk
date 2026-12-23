# @LAYER: 저장소 | @PORT: 21120·21121 | @ROLE: UPRO-D(기사) 원격 자리·대기열 표 — 정리(기한 지난 자리·끊긴 대기 빼기)와 빈자리를 대기 1번부터 내주기를 매번 한 거래로 · 빌리기·차례 받기·반납·계속 이어가기 | @KEY: TechSeatRepo
"""2026-12-10 강규진 주임(김주하 대표님 회의) — 총판·협력사는 다 합쳐 동시 원격 N자리, 다 차면 대기 번호.
결정 = docs/HANDOVER/결정_UPRO-D_다시구현_20261210.md · 시간 값은 tech_seat_service.py 맨 위 한 곳(여기는 받기만).

자리(tech_seat) = 회원 1명당 1줄(한 계정 동시 원격 1대) · deadline 이 지나면 정리 때 빠진다(계속 이어가기 응답이 끊긴 경우).
대기(tech_queue) = 회원 1명당 1줄 · offered_at > 0 = 차례가 와서 "연결하시겠습니까?" 를 받은 상태(그 시각부터 offer 초).
중계 서버 문지기가 tech_seat 를 읽기만 한다(칸 이름 바꾸면 server_patch/updesk_tech_gate.rs 도).
SQL 은 전부 자리표(?)로 값을 넣는다.
"""
import contextlib
import sqlite3

SCHEMA = """
create table if not exists tech_seat(
  member_id integer primary key, token_hash text not null, acquired_at integer not null,
  renewed_at integer not null default 0, deadline integer not null);
create index if not exists ix_tech_seat_token on tech_seat(token_hash);
create table if not exists tech_queue(
  member_id integer primary key, token_hash text not null, joined_at integer not null,
  last_poll integer not null, offered_at integer not null default 0);
"""


class TechSeatRepo:
    def __init__(self, db_path):
        self.db_path = db_path

    @contextlib.contextmanager
    def _tx(self):
        """한 거래(begin immediate) — 두 기사가 동시에 눌러도 자리 수가 넘치지 않게."""
        c = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            c.execute("begin immediate")
            try:
                yield c
                c.execute("commit")
            except Exception:
                c.execute("rollback")
                raise
        finally:
            c.close()

    def init(self):
        c = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
        try:
            c.executescript(SCHEMA)
        finally:
            c.close()

    # ── 안쪽: 정리 + 빈자리 내주기 (모든 동작 앞에서 같은 거래 안에) ──
    @staticmethod
    def _sweep(c, now, p):
        """p = {seats, offer, queue_alive, alive}. 기한 지난 자리 · 로그인이 끝난/신호 없는 자리·대기 ·
        폴링 끊긴 대기 · 3분 넘긴 차례를 빼고, 남는 자리만큼 대기 앞사람부터 차례를 준다."""
        dead = ("(select ended_at from tech_session s where s.token_hash = {t}.token_hash) > 0 or "
                "coalesce((select last_seen from tech_session s where s.token_hash = {t}.token_hash), 0) < ?")
        c.execute("delete from tech_seat where deadline < ? or " + dead.format(t="tech_seat"), (now, now - p["alive"]))
        c.execute("delete from tech_queue where last_poll < ? or (offered_at > 0 and offered_at + ? < ?) or "
                  + dead.format(t="tech_queue"), (now - p["queue_alive"], p["offer"], now, now - p["alive"]))
        used = c.execute("select count(*) from tech_seat").fetchone()[0]
        offered = c.execute("select count(*) from tech_queue where offered_at > 0").fetchone()[0]
        free = p["seats"] - used - offered
        if free > 0:
            c.execute("update tech_queue set offered_at = ? where member_id in (select member_id from tech_queue "
                      "where offered_at = 0 order by joined_at, member_id limit ?)", (now, free))

    @staticmethod
    def _position(c, member_id):
        r = c.execute("select joined_at from tech_queue where member_id = ?", (member_id,)).fetchone()
        if r is None:
            return 0
        return 1 + c.execute("select count(*) from tech_queue where joined_at < ? or (joined_at = ? and member_id < ?)",
                             (r[0], r[0], member_id)).fetchone()[0]

    def _state(self, c, member_id, token_hash, now, p):
        seat = c.execute("select token_hash from tech_seat where member_id = ?", (member_id,)).fetchone()
        if seat is not None:
            return ("granted", 0) if seat[0] == token_hash else ("gone", 0)
        q = c.execute("select token_hash, offered_at from tech_queue where member_id = ?", (member_id,)).fetchone()
        if q is None or q[0] != token_hash:
            return "gone", 0
        if q[1] > 0:
            return "offered", max(0, q[1] + p["offer"] - now)
        return "queued", self._position(c, member_id)

    # ── 기사 프로그램 ──
    def acquire(self, member_id, token_hash, now, p, company=""):
        """[연결] — (상태, 값). granted(자리 받음) · busy(이 계정이 이미 원격 중) · offered(남은 초) · queued(대기 번호) ·
        company_busy / company_wait(같은 회사 열쇠의 다른 아이디가 원격 중 / 대기 중 — 12/23 회사당 1명)."""
        with self._tx() as c:
            self._sweep(c, now, p)
            if c.execute("select 1 from tech_seat where member_id = ?", (member_id,)).fetchone():
                return "busy", 0
            if company:
                for t, st in (("tech_seat", "company_busy"), ("tech_queue", "company_wait")):
                    if c.execute("select 1 from " + t + " x join tech_member m on m.member_id = x.member_id "
                                 "where m.company = ? and x.member_id <> ?", (company, member_id)).fetchone():
                        return st, 0
            if c.execute("select 1 from tech_queue where member_id = ?", (member_id,)).fetchone():
                c.execute("update tech_queue set token_hash = ?, last_poll = ? where member_id = ?",
                          (token_hash, now, member_id))
                return self._state(c, member_id, token_hash, now, p)
            used = c.execute("select count(*) from tech_seat").fetchone()[0]
            offered = c.execute("select count(*) from tech_queue where offered_at > 0").fetchone()[0]
            if used + offered < p["seats"]:
                c.execute("insert into tech_seat(member_id, token_hash, acquired_at, deadline) values (?, ?, ?, ?)",
                          (member_id, token_hash, now, now + p["first"]))
                return "granted", 0
            c.execute("insert into tech_queue(member_id, token_hash, joined_at, last_poll) values (?, ?, ?, ?)",
                      (member_id, token_hash, now, now))
            return "queued", self._position(c, member_id)

    def poll(self, member_id, token_hash, now, p):
        """대기 중 5초마다 — 살아 있다고 알리고 지금 상태(queued 번호 · offered 남은 초 · granted · gone)."""
        with self._tx() as c:
            c.execute("update tech_queue set last_poll = ? where member_id = ? and token_hash = ?",
                      (now, member_id, token_hash))
            self._sweep(c, now, p)
            return self._state(c, member_id, token_hash, now, p)

    def accept(self, member_id, token_hash, now, p):
        """차례 창 [연결] — 3분 안이면 자리로 옮김(granted) · 아니면 gone."""
        with self._tx() as c:
            self._sweep(c, now, p)
            q = c.execute("select offered_at from tech_queue where member_id = ? and token_hash = ?",
                          (member_id, token_hash)).fetchone()
            if q is None or q[0] == 0:
                return "gone", 0
            c.execute("delete from tech_queue where member_id = ?", (member_id,))
            c.execute("insert into tech_seat(member_id, token_hash, acquired_at, deadline) values (?, ?, ?, ?) "
                      "on conflict(member_id) do nothing", (member_id, token_hash, now, now + p["first"]))
            return "granted", 0

    def leave(self, member_id, token_hash, now, p):
        """대기 취소·차례 창 [취소]·창 닫기 — 대기에서 빠짐(다음 사람에게 차례)."""
        with self._tx() as c:
            n = c.execute("delete from tech_queue where member_id = ? and token_hash = ?", (member_id, token_hash)).rowcount
            self._sweep(c, now, p)
            return n

    def renew(self, member_id, token_hash, now, deadline, p):
        """계속 이어가기 [승인] — 그 자리의 기한을 늦춤. 이미 빠진 자리면 False(원격을 끝내야 함)."""
        with self._tx() as c:
            self._sweep(c, now, p)
            return c.execute("update tech_seat set deadline = ?, renewed_at = ? where member_id = ? and token_hash = ?",
                             (deadline, now, member_id, token_hash)).rowcount > 0

    def release(self, member_id, token_hash, now, p):
        """원격 끝(창 닫기·[끝내기]·10초 무응답) — 자리 반납 → 대기 1번에게 차례."""
        with self._tx() as c:
            n = c.execute("delete from tech_seat where member_id = ? and token_hash = ?", (member_id, token_hash)).rowcount
            self._sweep(c, now, p)
            return n

    def drop_member(self, member_id, now, p):
        """본사 [자리 비우기]·로그인 풀기 — 그 회원의 자리·대기 모두 뺌."""
        with self._tx() as c:
            n = c.execute("delete from tech_seat where member_id = ?", (member_id,)).rowcount
            n += c.execute("delete from tech_queue where member_id = ?", (member_id,)).rowcount
            self._sweep(c, now, p)
            return n

    # ── NEXUS 화면 ──
    def live(self, now, p):
        """(자리 목록, 대기 목록) — 정리한 뒤의 모습."""
        with self._tx() as c:
            self._sweep(c, now, p)
            seats = [dict(r) for r in c.execute(
                "select s.member_id, s.acquired_at, s.renewed_at, s.deadline, m.username, m.name "
                "from tech_seat s left join tech_member m on m.member_id = s.member_id order by s.acquired_at")]
            queue = [dict(r) for r in c.execute(
                "select q.member_id, q.joined_at, q.offered_at, m.username, m.name "
                "from tech_queue q left join tech_member m on m.member_id = q.member_id "
                "order by q.joined_at, q.member_id")]
        return seats, queue
