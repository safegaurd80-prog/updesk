// @LAYER: 서비스(중계 서버 hbbs 안) | @PORT: 21116 | @ROLE: UP-Desk 새 PC 승인 문지기 — 기사가 연결하려는 고객 PC ID 가 승인됐고 기간 안인지 승인 목록(읽기 전용)으로 확인 · 막기 켬이면 거절 글을 돌려준다 | @KEY: refuse(id)
//! 2026-12-02 강규진 주임 승인(대표님 동의) · 스케치 docs/HANDOVER/스케치_UP-Desk_새PC승인_20261130.md 6-7.
//! 승인 목록은 승인 창구(infra/rustdesk/approval)가 쓰고, 이 파일은 읽기만 한다(같은 보관 칸 · 다른 파일).
//! 환경변수
//!   UPDESK_APPROVAL_DB      승인 목록 파일 절대 경로. 없으면 이 문지기는 꺼짐(공식 동작 그대로).
//!   UPDESK_APPROVAL_ENFORCE "1" 이면 막기. 그 밖이면 기록만(로그에 "막았을 것" 한 줄) — 새 프로그램 배포 전 단계.
//! 막기 켬에서 목록을 못 읽으면 거절한다(잠긴 쪽으로).
use hbb_common::log;
use once_cell::sync::Lazy;
use sqlx::{sqlite::SqliteConnectOptions, ConnectOptions, Connection, Row, SqliteConnection};
use std::{
    collections::HashMap,
    str::FromStr,
    sync::Mutex,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const TTL: Duration = Duration::from_secs(10);
const MAX_CACHE: usize = 20_000;
pub const REFUSE: &str =
    "승인되지 않은 PC입니다. 고객 PC 에서 승인 요청 후 담당자 승인이 필요합니다(또는 승인 기간이 끝났습니다).";

struct Cfg {
    path: String,
    enforce: bool,
}

static CFG: Lazy<Option<Cfg>> = Lazy::new(|| {
    let path = std::env::var("UPDESK_APPROVAL_DB").unwrap_or_default();
    let enforce = std::env::var("UPDESK_APPROVAL_ENFORCE").unwrap_or_default().trim() == "1";
    let path = path.trim().to_owned();
    if path.is_empty() {
        if enforce {
            // 막기를 켰는데 목록 위치가 없으면 전부 거절한다(설정 실수로 문이 열리지 않게).
            log::error!("updesk gate: ENFORCE=1 but UPDESK_APPROVAL_DB is empty — refusing all");
            return Some(Cfg { path: String::new(), enforce });
        }
        return None;
    }
    if !valid_path(&path) {
        log::error!("updesk gate: UPDESK_APPROVAL_DB must be an absolute plain path");
        return Some(Cfg { path: String::new(), enforce });
    }
    log::info!("updesk gate on (enforce={})", enforce);
    Some(Cfg { path, enforce })
});

static CACHE: Lazy<Mutex<HashMap<String, (bool, Instant)>>> =
    Lazy::new(|| Mutex::new(HashMap::new()));

/// 절대 경로 · 경로 문자 외의 것(? # % 따옴표 등)은 받지 않는다 — 접속 문자열에 끼어들기 방지.
fn valid_path(p: &str) -> bool {
    p.starts_with('/')
        && p.len() < 200
        && !p.contains("..")
        && p.chars().all(|c| c.is_ascii_alphanumeric() || "/._-".contains(c))
}

fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
}

/// None = 통과 · Some(글) = 거절. 이 PC(id)로 들어가는 연결마다 부른다.
pub async fn refuse(id: &str) -> Option<&'static str> {
    let cfg = (*CFG).as_ref()?;
    let ok = approved(&cfg.path, id).await;
    if ok {
        return None;
    }
    if cfg.enforce {
        log::info!("updesk gate: refused unapproved id {}", id);
        Some(REFUSE)
    } else {
        log::info!("updesk gate (log only): would refuse id {}", id);
        None
    }
}

/// 승인·기간 안이면 true. 목록을 못 읽으면 false(잠긴 쪽) — 실패는 저장해 두지 않고 다음에 다시 읽는다.
async fn approved(path: &str, id: &str) -> bool {
    if path.is_empty() {
        return false;
    }
    if let Ok(c) = CACHE.lock() {
        if let Some((v, at)) = c.get(id) {
            if at.elapsed() < TTL {
                return *v;
            }
        }
    }
    match lookup(path, id, now()).await {
        Ok(v) => {
            if let Ok(mut c) = CACHE.lock() {
                if c.len() >= MAX_CACHE {
                    c.clear();
                }
                c.insert(id.to_owned(), (v, Instant::now()));
            }
            v
        }
        Err(e) => {
            log::warn!("updesk gate: approval list read failed: {}", e);
            false
        }
    }
}

async fn lookup(path: &str, id: &str, now: i64) -> Result<bool, sqlx::Error> {
    // sqlx 는 열 때마다 journal_mode=WAL 로 바꾸려 해서 읽기 전용이면 "attempt to write a readonly database"(12/16 시험 12).
    // 승인 창구(파이썬 sqlite3) 목록은 DELETE 일지라 같은 값을 주면 아무것도 안 쓴다 — 창구를 WAL 로 바꾸면 여기도 같이 바꾼다.
    let mut opt = SqliteConnectOptions::from_str(&format!("sqlite://{}?mode=ro", path))?
        .journal_mode(sqlx::sqlite::SqliteJournalMode::Delete)
        .busy_timeout(Duration::from_secs(2));
    opt.disable_statement_logging();
    let mut conn = SqliteConnection::connect_with(&opt).await?;
    let row = sqlx::query("select expires_at from approval where id = ? and state = 'approved'")
        .bind(id)
        .fetch_optional(&mut conn)
        .await?;
    let _ = conn.close().await;
    Ok(match row {
        Some(r) => r.try_get::<i64, _>(0).unwrap_or(0) > now,
        None => false,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paths_are_checked() {
        assert!(valid_path("/root/updesk_approval.sqlite3"));
        assert!(!valid_path("relative.sqlite3"));
        assert!(!valid_path("/root/a.sqlite3?mode=rwc"));
        assert!(!valid_path("/root/../etc/x"));
    }

    #[test]
    fn lookup_reads_state_and_expiry() {
        let dir = std::env::temp_dir().join(format!("updesk_gate_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let p = dir.join("a.sqlite3");
        let path = p.to_str().unwrap().to_owned();
        let rt = hbb_common::tokio::runtime::Runtime::new().unwrap();
        rt.block_on(async {
            // 진짜 목록은 승인 창구(파이썬 sqlite3)가 만든다 = 기본 DELETE 일지. sqlx 기본(WAL)으로 만들면 읽기 오류를 못 잡는다(12/16 시험 12).
            let opt = SqliteConnectOptions::from_str(&format!("sqlite://{}?mode=rwc", path))
                .unwrap()
                .journal_mode(sqlx::sqlite::SqliteJournalMode::Delete);
            let mut c = SqliteConnection::connect_with(&opt).await.unwrap();
            sqlx::query("create table approval (id text primary key, state text, expires_at integer)")
                .execute(&mut c).await.unwrap();
            for (id, st, exp) in [("111111111", "approved", 2000), ("222222222", "approved", 500), ("333333333", "pending", 2000)] {
                sqlx::query("insert into approval values (?, ?, ?)")
                    .bind(id).bind(st).bind(exp).execute(&mut c).await.unwrap();
            }
            assert!(lookup(&path, "111111111", 1000).await.unwrap());
            assert!(!lookup(&path, "222222222", 1000).await.unwrap(), "기간 끝 = 거절");
            assert!(!lookup(&path, "333333333", 1000).await.unwrap(), "대기 = 거절");
            assert!(!lookup(&path, "444444444", 1000).await.unwrap(), "없음 = 거절");
            assert!(lookup("/nonexistent/x.sqlite3", "111111111", 1000).await.is_err(), "파일 없음 = 오류(→ 거절)");
            assert!(!approved("", "111111111").await, "경로 없음 = 거절");
        });
        let _ = std::fs::remove_dir_all(&dir);
    }
}
