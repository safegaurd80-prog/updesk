# @LAYER: 저장소 | @PORT: 21120 | @ROLE: UP-Desk 새 PC 승인 목록(승인 창구 전용 파일) 읽고 쓰기 + 중계 서버 기기 목록(PC 고유 열쇠) 읽기 전용 · 상태 바꾸기는 조건부 한 문장(겹친 요청에도 반쪽 없음) | @KEY: Repo
"""SQL 은 전부 자리표(?)로 값을 넣는다. 중계 서버 파일(db_v2.sqlite3)은 읽기 전용으로만 연다.

approval.state = pending · approved · rejected · cancelled  (끝난 승인 = approved 이면서 expires_at <= 지금)
"""
import contextlib
import sqlite3

SCHEMA = """
create table if not exists approval(
  id text primary key, state text not null, period_months integer not null default 0,
  requested_at integer not null default 0, decided_at integer not null default 0,
  expires_at integer not null default 0, decided_by text not null default '');
create index if not exists ix_approval_state on approval(state);
create table if not exists tech(
  id text primary key, pk_hex text not null, memo text not null default '',
  added_at integer not null, last_used integer not null default 0);
create table if not exists nonce(nonce text primary key, ts integer not null);
create table if not exists meta(k text primary key, v text not null);
"""
NONCE_KEEP = 1800


class Repo:
    def __init__(self, approval_db, hbbs_db):
        self.approval_db = approval_db
        self.hbbs_db = hbbs_db

    @contextlib.contextmanager
    def _c(self):
        c = sqlite3.connect(self.approval_db, timeout=5, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            yield c
        finally:
            c.close()

    def _hbbs(self):
        return sqlite3.connect(f"file:{self.hbbs_db}?mode=ro", uri=True, timeout=5)

    def init(self):
        with self._c() as c:
            c.executescript(SCHEMA)

    # ── 중계 서버 기기 목록(읽기 전용) ──
    def hbbs_pk(self, pc_id):
        c = self._hbbs()
        try:
            r = c.execute("select pk from peer where id = ?", (pc_id,)).fetchone()
        finally:
            c.close()
        return bytes(r[0]) if r and r[0] else None

    def hbbs_ids(self):
        c = self._hbbs()
        try:
            return [r[0] for r in c.execute("select id from peer")]
        finally:
            c.close()

    # ── 다시 보내기 막기 ──
    def use_nonce(self, nonce, now):
        """처음 본 값이면 True. 오래된 값은 지운다."""
        with self._c() as c:
            c.execute("delete from nonce where ts < ?", (now - NONCE_KEEP,))
            try:
                c.execute("insert into nonce(nonce, ts) values (?, ?)", (nonce, now))
            except sqlite3.IntegrityError:
                return False
        return True

    # ── 승인 목록 ──
    def get(self, pc_id):
        with self._c() as c:
            r = c.execute("select * from approval where id = ?", (pc_id,)).fetchone()
        return dict(r) if r else None

    def pending_count(self):
        with self._c() as c:
            return c.execute("select count(*) from approval where state = 'pending'").fetchone()[0]

    def put_request(self, pc_id, period, now):
        """새 요청 = 대기. 이미 대기·기간 안 승인이면 바꾸지 않는다(조건부 한 문장)."""
        with self._c() as c:
            c.execute(
                "insert into approval(id, state, period_months, requested_at) values (?, 'pending', ?, ?) "
                "on conflict(id) do update set state = 'pending', period_months = excluded.period_months, "
                "requested_at = excluded.requested_at, decided_at = 0, expires_at = 0, decided_by = '' "
                "where not (approval.state = 'pending' or (approval.state = 'approved' and approval.expires_at > ?))",
                (pc_id, period, now, now))

    def approve(self, pc_id, expires_at, by, now):
        with self._c() as c:
            n = c.execute(
                "update approval set state = 'approved', decided_at = ?, expires_at = ?, decided_by = ? "
                "where id = ? and state = 'pending'", (now, expires_at, by, pc_id)).rowcount
        return n == 1

    def set_state(self, pc_id, frm, to, by, now):
        """frm 상태일 때만 to 로(거절 = pending→rejected · 취소 = approved→cancelled)."""
        with self._c() as c:
            n = c.execute(
                "update approval set state = ?, decided_at = ?, decided_by = ? where id = ? and state = ?",
                (to, now, by, pc_id, frm)).rowcount
        return n == 1

    def purge_pending(self, before):
        with self._c() as c:
            return c.execute("delete from approval where state = 'pending' and requested_at < ?",
                             (before,)).rowcount

    def list(self, flt, now, limit):
        q = {
            "pending": ("select * from approval where state = 'pending' order by requested_at desc limit ?", ()),
            "approved": ("select * from approval where state = 'approved' and expires_at > ? "
                         "order by expires_at asc limit ?", (now,)),
            "expired": ("select * from approval where state = 'approved' and expires_at <= ? "
                        "order by expires_at desc limit ?", (now,)),
            "rejected": ("select * from approval where state = 'rejected' order by decided_at desc limit ?", ()),
        }[flt]
        with self._c() as c:
            return [dict(r) for r in c.execute(q[0], q[1] + (limit,))]

    def counts(self, now):
        """NEXUS 칸 숫자 — 대기·승인됨(기간 안)·만료·거절."""
        with self._c() as c:
            r = c.execute(
                "select sum(state = 'pending'), sum(state = 'approved' and expires_at > ?), "
                "sum(state = 'approved' and expires_at <= ?), sum(state = 'rejected') from approval",
                (now, now)).fetchone()
        return {k: int(v or 0) for k, v in zip(("pending", "approved", "expired", "rejected"), r)}

    def grandfather(self, ids, months, expires_at, now):
        """지금 기기 목록의 PC 를 한 번만 승인(이미 줄이 있는 PC 는 건드리지 않는다). 두 번째부터 -1."""
        with self._c() as c:
            c.execute("begin immediate")
            try:
                if c.execute("select 1 from meta where k = 'grandfathered'").fetchone():
                    c.execute("rollback")
                    return -1
                n = 0
                for pc_id in ids:
                    n += c.execute(
                        "insert or ignore into approval(id, state, period_months, requested_at, decided_at, "
                        "expires_at, decided_by) values (?, 'approved', ?, ?, ?, ?, 'existing')",
                        (pc_id, months, now, now, expires_at)).rowcount
                c.execute("insert into meta(k, v) values ('grandfathered', ?)", (str(now),))
                c.execute("commit")
            except Exception:
                c.execute("rollback")
                raise
        return n

    # ── 기사 PC ──
    def tech_get(self, pc_id):
        with self._c() as c:
            r = c.execute("select * from tech where id = ?", (pc_id,)).fetchone()
        return dict(r) if r else None

    def tech_touch(self, pc_id, now):
        with self._c() as c:
            c.execute("update tech set last_used = ? where id = ?", (now, pc_id))

    def tech_add(self, pc_id, pk_hex, memo, now):
        with self._c() as c:
            c.execute("insert into tech(id, pk_hex, memo, added_at) values (?, ?, ?, ?) "
                      "on conflict(id) do update set pk_hex = excluded.pk_hex, memo = excluded.memo",
                      (pc_id, pk_hex, memo, now))

    def tech_remove(self, pc_id):
        with self._c() as c:
            return c.execute("delete from tech where id = ?", (pc_id,)).rowcount

    def tech_list(self):
        with self._c() as c:
            return [dict(r) for r in c.execute("select * from tech order by added_at")]
