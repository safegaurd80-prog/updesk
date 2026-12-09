# @LAYER: 저장소 | @PORT: 21120·21121 | @ROLE: UP-Desk 기사 계정·로그인 기록(승인 창구 파일 안 두 표) 읽고 쓰기 — 계정(비밀번호는 해시만) · 로그인 증표(해시만) · 한 계정 한 PC 를 한 거래로 판정 · 끊기·로그인 풀기 때 증표 끝냄 | @KEY: TechAccountRepo
"""2026-12-09 강규진 주임(대표님 피드백) — 기사용은 우리가 만든 아이디·비밀번호로 로그인해야 연결.

SQL 은 전부 자리표(?)로 값을 넣는다(표·칸 이름은 이 파일의 고정 글자만).
중계 서버 문지기(server_patch/updesk_tech_gate.rs)가 tech_session·tech_account 를 읽기만 한다 — 칸 이름을 바꾸면 거기도 바꾼다.
"""
import contextlib
import re
import sqlite3

SCHEMA = """
create table if not exists tech_account(
  id text primary key, pw_hash text not null, org text not null, memo text not null default '',
  state text not null default 'active', created_at integer not null, created_by text not null default '',
  cut_at integer not null default 0, cut_by text not null default '',
  pw_changed_at integer not null default 0, fail_count integer not null default 0,
  locked_until integer not null default 0, last_login_at integer not null default 0,
  last_pc text not null default '');
create table if not exists tech_session(
  token_hash text primary key, account_id text not null, pc_id text not null,
  created_at integer not null, last_seen integer not null,
  ended_at integer not null default 0, end_reason text not null default '');
create index if not exists ix_tech_session_acc on tech_session(account_id, ended_at);
create table if not exists meta(k text primary key, v text not null);
"""
SEQ_RE = re.compile(r"^UHD([0-9]{1,6})$")
SESSION_KEEP = 30 * 86400   # 끝난 로그인 기록은 30일 뒤 지운다(표가 끝없이 크지 않게)


class TechAccountRepo:
    def __init__(self, db_path):
        self.db_path = db_path

    @contextlib.contextmanager
    def _c(self):
        c = sqlite3.connect(self.db_path, timeout=5, isolation_level=None)
        c.row_factory = sqlite3.Row
        try:
            yield c
        finally:
            c.close()

    def init(self):
        with self._c() as c:
            c.executescript(SCHEMA)

    # ── 계정 ──
    def count(self):
        with self._c() as c:
            return c.execute("select count(*) from tech_account").fetchone()[0]

    def get(self, acc_id):
        with self._c() as c:
            r = c.execute("select * from tech_account where id = ?", (acc_id,)).fetchone()
        return dict(r) if r else None

    def next_seq(self):
        """다음 UHD 번호 — 지금까지 쓴 가장 큰 번호 + 1(끊긴 계정 번호도 다시 쓰지 않는다)."""
        with self._c() as c:
            r = c.execute("select v from meta where k = 'tech_seq'").fetchone()
            seq = int(r[0]) if r and r[0].isdigit() else 0
            for (acc_id,) in c.execute("select id from tech_account"):
                m = SEQ_RE.match(acc_id)
                if m:
                    seq = max(seq, int(m.group(1)))
        return seq + 1

    def add(self, acc_id, pw_hash, org, memo, by, now):
        """새 계정. 같은 아이디가 있으면 False(대소문자 무시)."""
        with self._c() as c:
            c.execute("begin immediate")
            try:
                if c.execute("select 1 from tech_account where lower(id) = lower(?)", (acc_id,)).fetchone():
                    c.execute("rollback")
                    return False
                c.execute("insert into tech_account(id, pw_hash, org, memo, created_at, created_by, pw_changed_at) "
                          "values (?, ?, ?, ?, ?, ?, ?)", (acc_id, pw_hash, org, memo, now, by, now))
                m = SEQ_RE.match(acc_id)
                if m:
                    c.execute("insert into meta(k, v) values ('tech_seq', ?) on conflict(k) do update set v = "
                              "case when cast(meta.v as integer) < cast(excluded.v as integer) then excluded.v else meta.v end",
                              (m.group(1),))
                c.execute("commit")
            except Exception:
                c.execute("rollback")
                raise
        return True

    def set_password(self, acc_id, pw_hash, now):
        """비밀번호 바꾸기 — 그 계정의 로그인은 모두 끝낸다(예전 비밀번호로 받은 증표도 못 쓰게)."""
        with self._c() as c:
            c.execute("begin immediate")
            n = c.execute("update tech_account set pw_hash = ?, pw_changed_at = ?, fail_count = 0, locked_until = 0 "
                          "where id = ?", (pw_hash, now, acc_id)).rowcount
            c.execute("update tech_session set ended_at = ?, end_reason = 'password' where account_id = ? and ended_at = 0",
                      (now, acc_id))
            c.execute("commit")
        return n

    def cut(self, by, now, acc_id=None, org=None):
        """끊기 — 한 계정 또는 소속 통째. 로그인도 함께 끝낸다. 바뀐 계정 수."""
        col, val = ("id", acc_id) if acc_id is not None else ("org", org)
        with self._c() as c:
            c.execute("begin immediate")
            n = c.execute(f"update tech_account set state = 'cut', cut_at = ?, cut_by = ? where {col} = ? and state = 'active'",
                          (now, by, val)).rowcount
            c.execute(f"update tech_session set ended_at = ?, end_reason = 'cut' where ended_at = 0 and account_id in "
                      f"(select id from tech_account where {col} = ?)", (now, val))
            c.execute("commit")
        return n

    def restore(self, acc_id):
        with self._c() as c:
            return c.execute("update tech_account set state = 'active', cut_at = 0, cut_by = '', fail_count = 0, "
                             "locked_until = 0 where id = ? and state = 'cut'", (acc_id,)).rowcount

    def kick(self, acc_id, now):
        """로그인 풀기(비상용) — 계정·비밀번호는 그대로, 지금 로그인만 끝낸다."""
        with self._c() as c:
            return c.execute("update tech_session set ended_at = ?, end_reason = 'kick' where account_id = ? and ended_at = 0",
                             (now, acc_id)).rowcount

    def exists(self, acc_id=None, org=None):
        col, val = ("id", acc_id) if acc_id is not None else ("org", org)
        with self._c() as c:
            return c.execute(f"select 1 from tech_account where {col} = ? limit 1", (val,)).fetchone() is not None

    def list(self, now, alive):
        """NEXUS 목록 — 계정마다 지금 살아 있는 로그인(있으면 PC 번호·마지막 신호)."""
        with self._c() as c:
            rows = [dict(r) for r in c.execute(
                "select a.id, a.org, a.memo, a.state, a.created_at, a.created_by, a.cut_at, a.cut_by, "
                "a.last_login_at, a.locked_until, "
                "(select s.pc_id from tech_session s where s.account_id = a.id and s.ended_at = 0 and s.last_seen >= ? "
                " order by s.last_seen desc limit 1) as live_pc "
                "from tech_account a order by a.org, a.created_at", (now - alive,))]
        return rows

    def note_fail(self, acc_id, now, max_fail, lock_secs):
        """비밀번호 틀림 — max_fail 번째면 lock_secs 동안 잠그고 수를 0 으로."""
        with self._c() as c:
            c.execute("update tech_account set fail_count = fail_count + 1 where id = ?", (acc_id,))
            c.execute("update tech_account set locked_until = ?, fail_count = 0 where id = ? and fail_count >= ?",
                      (now + lock_secs, acc_id, max_fail))

    # ── 로그인 ──
    def login(self, acc_id, pc_id, token_hash, now, alive):
        """한 거래로: 오래 신호 없는 로그인 끝냄 → 다른 PC 에 살아 있는 로그인이 있으면 'busy'
        → 같은 PC 의 예전 로그인 끝냄 → 새 증표 저장. 동시에 두 PC 가 눌러도 하나만 통과."""
        with self._c() as c:
            c.execute("begin immediate")
            try:
                c.execute("update tech_session set ended_at = ?, end_reason = 'idle' "
                          "where account_id = ? and ended_at = 0 and last_seen < ?", (now, acc_id, now - alive))
                if c.execute("select 1 from tech_session where account_id = ? and ended_at = 0 and pc_id <> ?",
                             (acc_id, pc_id)).fetchone():
                    c.execute("rollback")
                    return "busy"
                c.execute("update tech_session set ended_at = ?, end_reason = 'relogin' "
                          "where account_id = ? and ended_at = 0", (now, acc_id))
                c.execute("insert into tech_session(token_hash, account_id, pc_id, created_at, last_seen) "
                          "values (?, ?, ?, ?, ?)", (token_hash, acc_id, pc_id, now, now))
                c.execute("update tech_account set last_login_at = ?, last_pc = ?, fail_count = 0, locked_until = 0 "
                          "where id = ?", (now, pc_id, acc_id))
                c.execute("delete from tech_session where ended_at > 0 and ended_at < ?", (now - SESSION_KEEP,))
                c.execute("commit")
            except Exception:
                c.execute("rollback")
                raise
        return "ok"

    def touch(self, token_hash, now, alive, max_age):
        """살아 있음 신호 — 증표가 살아 있으면 마지막 신호 시각을 지금으로 하고 계정 dict.
        끝났거나 끊긴 계정이거나 오래됐으면 이유 글자(str)."""
        with self._c() as c:
            r = c.execute("select s.account_id, s.created_at, s.last_seen, s.ended_at, s.end_reason, a.state, a.memo, a.org "
                          "from tech_session s join tech_account a on a.id = s.account_id where s.token_hash = ?",
                          (token_hash,)).fetchone()
            if r is None:
                return "unknown"
            if r["ended_at"]:
                return r["end_reason"] or "ended"
            if r["state"] != "active":
                return "cut"
            if now - r["created_at"] > max_age or now - r["last_seen"] > alive:
                c.execute("update tech_session set ended_at = ?, end_reason = 'idle' where token_hash = ? and ended_at = 0",
                          (now, token_hash))
                return "idle"
            c.execute("update tech_session set last_seen = ? where token_hash = ? and ended_at = 0", (now, token_hash))
        return {"id": r["account_id"], "memo": r["memo"], "org": r["org"]}

    def end(self, token_hash, now, reason):
        with self._c() as c:
            return c.execute("update tech_session set ended_at = ?, end_reason = ? where token_hash = ? and ended_at = 0",
                             (now, reason, token_hash)).rowcount
