# @LAYER: 저장소 | @PORT: 21120·21121 | @ROLE: UPRO-D(기사) 회원·로그인 기록(승인 창구 파일 안 세 표) 읽고 쓰기 — NEXUS 회원(번호·관리자/협력사·첫 원격·만료·연장 요청) · 비밀번호 틀림 잠금(아이디별) · 로그인 증표(해시만) · 한 계정 한 PC 를 한 거래로 | @KEY: TechAccountRepo
"""2026-12-10 강규진 주임(김주하 대표님 회의) — 기사용은 각자의 NEXUS 아이디·비밀번호로 로그인.
결정 = docs/HANDOVER/결정_UPRO-D_다시구현_20261210.md · 비밀번호는 이 파일에 없다(NEXUS 가 확인 · 여기는 결과만).

SQL 은 전부 자리표(?)로 값을 넣는다(표·칸 이름은 이 파일의 고정 글자만).
중계 서버 문지기(server_patch/updesk_tech_gate.rs)가 tech_session·tech_seat 를 읽기만 한다 — 칸 이름을 바꾸면 거기도 바꾼다.
"""
import contextlib
import sqlite3

SCHEMA = """
create table if not exists tech_member(
  member_id integer primary key, username text not null, name text not null default '',
  kind text not null, first_remote_at integer not null default 0, expires_at integer not null default 0,
  renew_state text not null default '', renew_req_at integer not null default 0,
  renewed_at integer not null default 0, renewed_by text not null default '',
  last_login_at integer not null default 0, company text not null default '');
create table if not exists tech_lock(
  username text primary key, fail_count integer not null default 0, locked_until integer not null default 0);
create table if not exists tech_session(
  token_hash text primary key, member_id integer not null, kind text not null, pc_id text not null,
  created_at integer not null, last_seen integer not null,
  ended_at integer not null default 0, end_reason text not null default '');
create index if not exists ix_tech_session_mem on tech_session(member_id, ended_at);
"""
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
            cols = {r[1] for r in c.execute("pragma table_info(tech_member)")}
            if "company" not in cols:   # 12/23 이전 파일 — 회사 열쇠 칸(사업자번호 해시 · 번호 자체 아님) 더하기
                c.execute("alter table tech_member add column company text not null default ''")

    # ── 비밀번호 틀림 잠금(아이디별 · 소문자) ──
    def locked_until(self, username):
        with self._c() as c:
            r = c.execute("select locked_until from tech_lock where username = ?", (username.lower(),)).fetchone()
        return r[0] if r else 0

    def note_fail(self, username, now, max_fail, lock_secs):
        """틀림 1번 더 — max_fail 번째면 lock_secs 동안 잠그고 수를 0 으로."""
        u = username.lower()
        with self._c() as c:
            c.execute("begin immediate")
            try:
                c.execute("insert into tech_lock(username, fail_count) values (?, 1) "
                          "on conflict(username) do update set fail_count = fail_count + 1", (u,))
                c.execute("update tech_lock set locked_until = ?, fail_count = 0 where username = ? and fail_count >= ?",
                          (now + lock_secs, u, max_fail))
                c.execute("commit")
            except Exception:
                c.execute("rollback")
                raise

    def clear_fail(self, username):
        with self._c() as c:
            c.execute("delete from tech_lock where username = ?", (username.lower(),))

    # ── 회원(NEXUS 번호 기준) ──
    def get(self, member_id):
        with self._c() as c:
            r = c.execute("select * from tech_member where member_id = ?", (member_id,)).fetchone()
        return dict(r) if r else None

    def upsert(self, member_id, username, name, kind, now, company=""):
        """로그인 성공 때 — NEXUS 가 알려 준 아이디·이름·종류·회사 열쇠를 새로 적는다(기간 칸은 그대로)."""
        with self._c() as c:
            c.execute("insert into tech_member(member_id, username, name, kind, last_login_at, company) "
                      "values (?, ?, ?, ?, ?, ?) "
                      "on conflict(member_id) do update set username = excluded.username, name = excluded.name, "
                      "kind = excluded.kind, last_login_at = excluded.last_login_at, company = excluded.company",
                      (member_id, username, name, kind, now, company or ""))

    def start_period(self, member_id, now, expires_at):
        """첫 원격 — 처음 한 번만 적힌다(두 번 불러도 처음 값 그대로)."""
        with self._c() as c:
            return c.execute("update tech_member set first_remote_at = ?, expires_at = ? "
                             "where member_id = ? and first_remote_at = 0", (now, expires_at, member_id)).rowcount

    def ask_renew(self, member_id, now):
        """기간 끝난 뒤 로그인 — 연장 요청 1건(이미 요청·거절 상태면 그대로). 새로 접수했으면 1."""
        with self._c() as c:
            return c.execute("update tech_member set renew_state = 'asked', renew_req_at = ? "
                             "where member_id = ? and renew_state = ''", (now, member_id)).rowcount

    def renew(self, member_id, expires_at, by, now):
        """연장 승인·6개월 연장 — 새 만료일 · 요청 표시 지움(처음 원격 전인 회원은 바꿀 것 없음 → 0)."""
        with self._c() as c:
            return c.execute("update tech_member set expires_at = ?, renew_state = '', renew_req_at = 0, "
                             "renewed_at = ?, renewed_by = ? where member_id = ? and first_remote_at > 0",
                             (expires_at, now, by, member_id)).rowcount

    def refuse_renew(self, member_id, by, now):
        with self._c() as c:
            return c.execute("update tech_member set renew_state = 'refused', renewed_at = ?, renewed_by = ? "
                             "where member_id = ? and renew_state = 'asked'", (now, by, member_id)).rowcount

    def members(self):
        with self._c() as c:
            return [dict(r) for r in c.execute(
                "select member_id, username, name, kind, first_remote_at, expires_at, renew_state, renew_req_at, "
                "renewed_at, renewed_by, last_login_at, company from tech_member order by username")]

    # ── 로그인 ──
    def login(self, member_id, kind, pc_id, token_hash, now, alive):
        """한 거래로: 오래 신호 없는 로그인 끝냄 → 다른 PC 에 살아 있는 로그인이 있으면 'busy'
        → 같은 PC 의 예전 로그인 끝냄 → 새 증표 저장. 동시에 두 PC 가 눌러도 하나만 통과."""
        with self._c() as c:
            c.execute("begin immediate")
            try:
                c.execute("update tech_session set ended_at = ?, end_reason = 'idle' "
                          "where member_id = ? and ended_at = 0 and last_seen < ?", (now, member_id, now - alive))
                if c.execute("select 1 from tech_session where member_id = ? and ended_at = 0 and pc_id <> ?",
                             (member_id, pc_id)).fetchone():
                    c.execute("rollback")
                    return "busy"
                c.execute("update tech_session set ended_at = ?, end_reason = 'relogin' "
                          "where member_id = ? and ended_at = 0", (now, member_id))
                c.execute("insert into tech_session(token_hash, member_id, kind, pc_id, created_at, last_seen) "
                          "values (?, ?, ?, ?, ?, ?)", (token_hash, member_id, kind, pc_id, now, now))
                c.execute("delete from tech_session where ended_at > 0 and ended_at < ?", (now - SESSION_KEEP,))
                c.execute("commit")
            except Exception:
                c.execute("rollback")
                raise
        return "ok"

    def touch(self, token_hash, now, alive, max_age):
        """살아 있음 신호 — 증표가 살아 있으면 마지막 신호 시각을 지금으로 하고 로그인 dict.
        끝났거나 오래됐으면 이유 글자(str)."""
        with self._c() as c:
            r = c.execute("select * from tech_session where token_hash = ?", (token_hash,)).fetchone()
            if r is None:
                return "unknown"
            if r["ended_at"]:
                return r["end_reason"] or "ended"
            if now - r["created_at"] > max_age or now - r["last_seen"] > alive:
                c.execute("update tech_session set ended_at = ?, end_reason = 'idle' where token_hash = ? and ended_at = 0",
                          (now, token_hash))
                return "idle"
            c.execute("update tech_session set last_seen = ? where token_hash = ? and ended_at = 0", (now, token_hash))
        return dict(r)

    def member_of(self, token_hash):
        """증표 해시 → 회원 번호(끝난 로그인이어도) · 없으면 None."""
        with self._c() as c:
            r = c.execute("select member_id from tech_session where token_hash = ?", (token_hash,)).fetchone()
        return r[0] if r else None

    def end(self, token_hash, now, reason):
        with self._c() as c:
            return c.execute("update tech_session set ended_at = ?, end_reason = ? where token_hash = ? and ended_at = 0",
                             (now, reason, token_hash)).rowcount

    def end_member(self, member_id, now, reason):
        """그 회원의 살아 있는 로그인 전부 끝냄(로그인 풀기·기간 끝)."""
        with self._c() as c:
            return c.execute("update tech_session set ended_at = ?, end_reason = ? where member_id = ? and ended_at = 0",
                             (now, reason, member_id)).rowcount
