// @LAYER: 서비스(중계 서버 hbbs 안) | @PORT: 21116 | @ROLE: UPRO-D(기사) 문지기 — 연결하는 쪽이 보낸 로그인 증표(token 칸)를 로그인 기록·원격 자리 표(읽기 전용)와 확인 · 로그인 안 함·끝난 로그인·3분 넘게 신호 없음·(협력사) 원격 자리 없음이면 막기 켬일 때 거절 · 관리자는 자리 없이 통과 | @KEY: refuse(target, token)
//! 2026-12-10 강규진 주임(김주하 대표님 회의) — 기사용 = NEXUS 아이디 로그인 · 협력사 다 합쳐 10자리 · 대기열(결정 = docs/HANDOVER/결정_UPRO-D_다시구현_20261210.md).
//! 증표를 주는 곳 = approval/tech_account_service.py · 자리를 주는 곳 = approval/tech_seat_service.py.
//! 원본 프로그램은 로그인하면 받은 증표(access_token)를 연결 요청의 token 칸에 실어 보낸다(src/ui_session_interface.rs io_loop).
//! 중계 서버는 고객 PC 로 넘길 때 이 칸을 지운다(relay_request_for_peer) — 고객 PC 에는 가지 않는다.
//! 기록에는 증표를 쓰지 않는다(해시로만 찾고, 남기는 건 회원 번호와 까닭).
//! 환경변수
//!   UPDESK_APPROVAL_DB   로그인 기록 파일(승인 목록과 같은 파일). 없으면 이 문지기는 꺼짐.
//!   UPDESK_TECH_ENFORCE  "1" 이면 막기. 그 밖이면 기록만("막았을 것" 한 줄) — 새 기사용을 다 깐 뒤에 켠다.
//! 막기 켬에서 기록을 못 읽으면 거절한다(잠긴 쪽으로).
use hbb_common::log;
use once_cell::sync::Lazy;
use sodiumoxide::crypto::hash::sha256;
use sqlx::{sqlite::SqliteConnectOptions, ConnectOptions, Connection, Row, SqliteConnection};
use std::{
    collections::HashMap,
    str::FromStr,
    sync::Mutex,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const TTL: Duration = Duration::from_secs(10);
const MAX_CACHE: usize = 5_000;
const ALIVE: i64 = 180 + 60; // 승인 창구 ALIVE(3분) + 10초 기억·시계 차이 여유
const MAX_AGE: i64 = 86_400; // 증표는 길어도 하루(승인 창구와 같음)
const SEAT_GRACE: i64 = 15; // 자리 기한 — 10초 기억 + 시계 차이 여유
pub const REFUSE: &str = "NEXUS 아이디로 로그인해 주세요. 계속 안 되면 UHDPRO 본사로 문의해 주세요.";
pub const REFUSE_SEAT: &str = "원격 자리를 받은 뒤 연결해 주세요. 프로그램에서 [연결]을 다시 누르면 자리·대기 번호를 받습니다.";

/// 로그인 기록 한 줄 = (회원 번호, 종류 admin|partner, 만든 초, 마지막 신호 초, 끝난 초, 자리 기한 초 — 자리 없으면 0)
type Row6 = (i64, String, i64, i64, i64, i64);

struct Cfg {
    path: String,
    enforce: bool,
}

static CFG: Lazy<Option<Cfg>> = Lazy::new(|| {
    let path = std::env::var("UPDESK_APPROVAL_DB").unwrap_or_default().trim().to_owned();
    let enforce = std::env::var("UPDESK_TECH_ENFORCE").unwrap_or_default().trim() == "1";
    if path.is_empty() {
        if enforce {
            // 막기를 켰는데 기록 위치가 없으면 전부 거절한다(설정 실수로 문이 열리지 않게).
            log::error!("updesk tech gate: ENFORCE=1 but UPDESK_APPROVAL_DB is empty — refusing all");
            return Some(Cfg { path, enforce });
        }
        return None;
    }
    if !valid_path(&path) {
        log::error!("updesk tech gate: UPDESK_APPROVAL_DB must be an absolute plain path");
        return Some(Cfg { path: String::new(), enforce });
    }
    log::info!("updesk tech gate on (login, enforce={})", enforce);
    Some(Cfg { path, enforce })
});

/// 증표 해시 → 로그인 기록을 10초 기억. 없는 증표도 None 으로 기억(같은 거절에 파일을 매번 열지 않게).
static CACHE: Lazy<Mutex<HashMap<String, (Option<Row6>, Instant)>>> = Lazy::new(|| Mutex::new(HashMap::new()));

fn valid_path(p: &str) -> bool {
    p.starts_with('/')
        && p.len() < 200
        && !p.contains("..")
        && p.chars().all(|c| c.is_ascii_alphanumeric() || "/._-".contains(c))
}

/// 증표 모양 = secrets.token_urlsafe(32) → 43자 영문·숫자·-_
fn valid_token(t: &str) -> bool {
    t.len() == 43 && t.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'-' || b == b'_')
}

fn token_hash(t: &str) -> String {
    sha256::hash(t.as_bytes()).0.iter().map(|b| format!("{:02x}", b)).collect()
}

fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
}

/// 거절 까닭(기록용 짧은 말) — None = 통과. row = 로그인 기록 · 못 읽으면 Err(→ 거절).
fn judge(token: &str, now: i64, row: Result<Option<Row6>, String>) -> Option<String> {
    if token.is_empty() {
        return Some("no login".into());
    }
    if !valid_token(token) {
        return Some("bad token".into());
    }
    let (acc, kind, created, last_seen, ended, seat_deadline) = match row {
        Ok(Some(r)) => r,
        Ok(None) => return Some("unknown login".into()),
        Err(e) => return Some(format!("login list unreadable ({})", e)),
    };
    if kind != "admin" && kind != "partner" {
        return Some(format!("bad kind {}", acc));
    }
    if ended != 0 {
        return Some(format!("ended login {}", acc));
    }
    if now - created > MAX_AGE {
        return Some(format!("old login {}", acc));
    }
    if now - last_seen > ALIVE {
        return Some(format!("idle login {}", acc));
    }
    // 협력사 = 원격 자리(10자리 중 하나)를 받은 증표만 · 관리자 = 자리 없이 통과(12/10)
    if kind == "partner" && seat_deadline + SEAT_GRACE < now {
        return Some(format!("no seat {}", acc));
    }
    None
}

/// None = 통과 · Some(글) = 거절. 고객 PC(target)로 가는 연결 요청마다 부른다.
pub async fn refuse(target: &str, token: &str) -> Option<&'static str> {
    let cfg = (*CFG).as_ref()?;
    let row = if cfg.path.is_empty() {
        Err("no path".to_owned())
    } else if valid_token(token) {
        cached_row(&cfg.path, &token_hash(token)).await
    } else {
        Ok(None)
    };
    let why = judge(token, now(), row)?;
    if cfg.enforce {
        log::info!("updesk tech gate: refused connect to {}: {}", target, why);
        Some(if why.starts_with("no seat") { REFUSE_SEAT } else { REFUSE })
    } else {
        log::info!("updesk tech gate (log only): would refuse connect to {}: {}", target, why);
        None
    }
}

async fn cached_row(path: &str, hash: &str) -> Result<Option<Row6>, String> {
    if let Ok(c) = CACHE.lock() {
        if let Some((v, at)) = c.get(hash) {
            if at.elapsed() < TTL {
                return Ok(v.clone());
            }
        }
    }
    match lookup(path, hash).await {
        Ok(v) => {
            if let Ok(mut c) = CACHE.lock() {
                if c.len() >= MAX_CACHE {
                    c.clear();
                }
                c.insert(hash.to_owned(), (v.clone(), Instant::now()));
            }
            Ok(v)
        }
        Err(e) => {
            log::warn!("updesk tech gate: login list read failed: {}", e);
            Err("read failed".to_owned())
        }
    }
}

async fn lookup(path: &str, hash: &str) -> Result<Option<Row6>, sqlx::Error> {
    // sqlx 는 열 때마다 journal_mode=WAL 로 바꾸려 해서 읽기 전용이면 "attempt to write a readonly database"(12/16 시험 12).
    // 승인 창구(파이썬 sqlite3) 목록은 DELETE 일지라 같은 값을 주면 아무것도 안 쓴다 — 창구를 WAL 로 바꾸면 여기도 같이 바꾼다.
    let mut opt = SqliteConnectOptions::from_str(&format!("sqlite://{}?mode=ro", path))?
        .journal_mode(sqlx::sqlite::SqliteJournalMode::Delete)
        .busy_timeout(Duration::from_secs(2));
    opt.disable_statement_logging();
    let mut conn = SqliteConnection::connect_with(&opt).await?;
    let row = sqlx::query(
        "select s.member_id, s.kind, s.created_at, s.last_seen, s.ended_at, \
         coalesce((select t.deadline from tech_seat t where t.token_hash = s.token_hash \
         and t.member_id = s.member_id), 0) from tech_session s where s.token_hash = ?",
    )
    .bind(hash)
    .fetch_optional(&mut conn)
    .await?;
    let _ = conn.close().await;
    Ok(row.and_then(|r| {
        Some((
            r.try_get::<i64, _>(0).ok()?,
            r.try_get::<String, _>(1).ok()?,
            r.try_get::<i64, _>(2).ok()?,
            r.try_get::<i64, _>(3).ok()?,
            r.try_get::<i64, _>(4).ok()?,
            r.try_get::<i64, _>(5).ok()?,
        ))
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    const T: &str = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_abcde";

    fn row(kind: &str, created: i64, seen: i64, ended: i64, seat: i64) -> Result<Option<Row6>, String> {
        Ok(Some((11, kind.to_owned(), created, seen, ended, seat)))
    }

    #[test]
    fn judges_logins_and_seats() {
        assert_eq!(T.len(), 43);
        assert_eq!(judge(T, 1000, row("partner", 900, 990, 0, 1500)), None, "살아 있는 로그인 + 자리 = 통과");
        assert_eq!(judge(T, 1000, row("admin", 900, 990, 0, 0)), None, "관리자는 자리 없이 통과");
        assert!(judge(T, 1000, row("partner", 900, 990, 0, 0)).unwrap().starts_with("no seat"), "자리 없음(대기 중·우회)");
        assert!(judge(T, 1000, row("partner", 900, 990, 0, 1000 - SEAT_GRACE - 1)).unwrap().starts_with("no seat"), "자리 기한 지남");
        assert_eq!(judge(T, 1000, row("partner", 900, 990, 0, 1000 - SEAT_GRACE)), None, "기억 여유 안");
        assert!(judge(T, 1000, row("none", 900, 990, 0, 1500)).unwrap().starts_with("bad kind"), "모르는 종류");
        assert!(judge(T, 1000, row("partner", 900, 990, 950, 1500)).unwrap().starts_with("ended"), "로그아웃·로그인 풀기·다른 PC·기간 끝");
        assert!(judge(T, 1000 + ALIVE + 1, row("admin", 900, 1000, 0, 0)).unwrap().starts_with("idle"), "PC 꺼짐(신호 없음)");
        assert!(judge(T, 900 + MAX_AGE + 1, row("admin", 900, 900 + MAX_AGE, 0, 0)).unwrap().starts_with("old"), "하루 넘음");
        assert!(judge(T, 1000, Ok(None)).unwrap().starts_with("unknown"), "모르는 증표");
        assert!(judge(T, 1000, Err("x".into())).unwrap().starts_with("login list unreadable"), "못 읽으면 거절");
        assert_eq!(judge("", 1000, row("admin", 900, 990, 0, 0)).unwrap(), "no login", "로그인 안 함·옛 기사용·원본");
        for bad in ["short", "updesk-tech-v1:111222333:1000:00", &"a".repeat(44), "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789+/abcde"] {
            assert_eq!(judge(bad, 1000, row("admin", 900, 990, 0, 0)).unwrap(), "bad token", "{}", bad);
        }
    }

    #[test]
    fn hash_matches_python_sha256() {
        // approval/tech_account_service.py token_hash 와 같은 값이어야 서로 찾는다(파이썬 hashlib.sha256("abc").hexdigest()).
        assert_eq!(token_hash("abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }

    #[test]
    fn lookup_reads_session_and_seat() {
        let dir = std::env::temp_dir().join(format!("updesk_tech_gate_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("a.sqlite3").to_str().unwrap().to_owned();
        let rt = hbb_common::tokio::runtime::Runtime::new().unwrap();
        rt.block_on(async {
            // 진짜 목록은 승인 창구(파이썬 sqlite3)가 만든다 = 기본 DELETE 일지. sqlx 기본(WAL)으로 만들면 읽기 오류를 못 잡는다(12/16 시험 12).
            let opt = SqliteConnectOptions::from_str(&format!("sqlite://{}?mode=rwc", path))
                .unwrap()
                .journal_mode(sqlx::sqlite::SqliteJournalMode::Delete);
            let mut c = SqliteConnection::connect_with(&opt).await.unwrap();
            for q in [
                // 칸 = approval/tech_account_repo.py · tech_seat_repo.py SCHEMA 와 같게
                "create table tech_session (token_hash text primary key, member_id integer, kind text, pc_id text, created_at integer, last_seen integer, ended_at integer, end_reason text)",
                "create table tech_seat (member_id integer primary key, token_hash text, acquired_at integer, renewed_at integer, deadline integer)",
                "insert into tech_session values ('h1', 11, 'partner', '111222333', 10, 20, 0, '')",
                "insert into tech_session values ('h2', 12, 'partner', '111222334', 10, 20, 0, '')",
                "insert into tech_session values ('h3', 1, 'admin', '111222335', 10, 20, 0, '')",
                "insert into tech_seat values (11, 'h1', 15, 0, 640)",
                "insert into tech_seat values (12, 'old', 15, 0, 640)",
            ] {
                sqlx::query(q).execute(&mut c).await.unwrap();
            }
            assert_eq!(lookup(&path, "h1").await.unwrap(), Some((11, "partner".to_owned(), 10, 20, 0, 640)));
            assert_eq!(lookup(&path, "h2").await.unwrap(), Some((12, "partner".to_owned(), 10, 20, 0, 0)), "다른 증표의 자리는 안 셈");
            assert_eq!(lookup(&path, "h3").await.unwrap(), Some((1, "admin".to_owned(), 10, 20, 0, 0)));
            assert_eq!(lookup(&path, "h9").await.unwrap(), None);
            assert!(lookup("/nonexistent/x.sqlite3", "h1").await.is_err(), "파일 없음 = 오류(→ 거절)");
        });
        let _ = std::fs::remove_dir_all(&dir);
    }
}
