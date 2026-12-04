// @LAYER: 서비스(중계 서버 hbbs 안) | @PORT: 21116 | @ROLE: UP-Desk 기사 PC 문지기 — 연결하는 쪽이 보낸 「내 PC 표」(기사 PC ID·시각·서명)를 기사 PC 목록(읽기 전용)과 서명으로 확인 · 등록 안 됨·끊김·서명 틀림이면 막기 켬일 때 거절 | @KEY: refuse(target, token)
//! 2026-12-04 강규진 주임 "그럼 기사PC 그렇게 진행시켜줘" — 총판에 기사용을 줘도 NEXUS 에서 끊을 수 있게.
//! 스케치 docs/preview/nexus_UP-Desk_기사PC등록_스케치_20261204.html · 표를 만드는 쪽 = client_patch/updesk_tech_ticket.rs.
//! 표 = "updesk-tech-v1:{기사 PC ID}:{초}:{서명 hex}" · 서명 글 = "updesk-tech-v1\n{기사 PC ID}\n{연결할 고객 PC ID}\n{초}"
//! 서명 확인 열쇠 = 등록 때 적어 둔 그 PC 고유 열쇠(tech.pk_hex). 표는 연결 요청의 token 칸으로 오고,
//! 중계 서버는 고객 PC 로 넘길 때 이 칸을 지운다(relay_request_for_peer) — 고객 PC 에는 가지 않는다.
//! 환경변수
//!   UPDESK_APPROVAL_DB   기사 PC 목록 파일(승인 목록과 같은 파일). 없으면 이 문지기는 꺼짐.
//!   UPDESK_TECH_ENFORCE  "1" 이면 막기. 그 밖이면 기록만("막았을 것" 한 줄) — 새 기사용을 다 깐 뒤에 켠다.
//! 막기 켬에서 목록을 못 읽으면 거절한다(잠긴 쪽으로). 표 값은 기록에 남기지 않는다(기사 PC ID 와 까닭만).
use hbb_common::log;
use once_cell::sync::Lazy;
use sodiumoxide::crypto::sign;
use sqlx::{sqlite::SqliteConnectOptions, ConnectOptions, Connection, Row, SqliteConnection};
use std::{
    collections::HashMap,
    str::FromStr,
    sync::Mutex,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

const TTL: Duration = Duration::from_secs(10);
const MAX_CACHE: usize = 5_000;
const SKEW: i64 = 900; // PC 시계가 15분까지 틀려도 받는다(승인 창구와 같음)
const MAX_TOKEN: usize = 200;
pub const REFUSE: &str = "등록되지 않은 기사 PC 입니다. UHDPRO 본사로 문의해 주세요.";

struct Cfg {
    path: String,
    enforce: bool,
}

static CFG: Lazy<Option<Cfg>> = Lazy::new(|| {
    let path = std::env::var("UPDESK_APPROVAL_DB").unwrap_or_default().trim().to_owned();
    let enforce = std::env::var("UPDESK_TECH_ENFORCE").unwrap_or_default().trim() == "1";
    if path.is_empty() {
        if enforce {
            // 막기를 켰는데 목록 위치가 없으면 전부 거절한다(설정 실수로 문이 열리지 않게).
            log::error!("updesk tech gate: ENFORCE=1 but UPDESK_APPROVAL_DB is empty — refusing all");
            return Some(Cfg { path, enforce });
        }
        return None;
    }
    if !valid_path(&path) {
        log::error!("updesk tech gate: UPDESK_APPROVAL_DB must be an absolute plain path");
        return Some(Cfg { path: String::new(), enforce });
    }
    log::info!("updesk tech gate on (enforce={})", enforce);
    Some(Cfg { path, enforce })
});

/// 기사 PC ID → (등록 열쇠, 상태) 를 10초 기억. 없는 PC 도 None 으로 기억(같은 거절에 파일을 매번 열지 않게).
static CACHE: Lazy<Mutex<HashMap<String, (Option<(Vec<u8>, String)>, Instant)>>> =
    Lazy::new(|| Mutex::new(HashMap::new()));

fn valid_path(p: &str) -> bool {
    p.starts_with('/')
        && p.len() < 200
        && !p.contains("..")
        && p.chars().all(|c| c.is_ascii_alphanumeric() || "/._-".contains(c))
}

fn valid_id(s: &str) -> bool {
    (6..=30).contains(&s.len()) && s.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-')
}

fn now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
}

fn unhex(s: &str) -> Option<Vec<u8>> {
    if s.len() % 2 != 0 || !s.bytes().all(|b| b.is_ascii_hexdigit()) {
        return None;
    }
    (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).ok()).collect()
}

/// 표를 나눈다 → (기사 PC ID, 초, 서명). 모양이 틀리면 None.
fn parse(token: &str) -> Option<(&str, i64, Vec<u8>)> {
    if token.len() > MAX_TOKEN {
        return None;
    }
    let rest = token.strip_prefix("updesk-tech-v1:")?;
    let mut it = rest.split(':');
    let (id, ts, sig) = (it.next()?, it.next()?, it.next()?);
    if it.next().is_some() || !valid_id(id) || ts.is_empty() || ts.len() > 12 || !ts.bytes().all(|b| b.is_ascii_digit()) {
        return None;
    }
    let sig = unhex(sig)?;
    if sig.len() != sign::SIGNATUREBYTES {
        return None;
    }
    Some((id, ts.parse().ok()?, sig))
}

pub fn message(tech: &str, target: &str, ts: i64) -> String {
    format!("updesk-tech-v1\n{}\n{}\n{}", tech, target, ts)
}

/// 거절 까닭(기록용 짧은 말) — None = 통과. row = 목록에서 읽은 (열쇠, 상태) · 못 읽으면 Err(→ 거절).
fn judge(target: &str, token: &str, now: i64, row: impl FnOnce(&str) -> Result<Option<(Vec<u8>, String)>, String>) -> Option<String> {
    let Some((tech, ts, sig)) = parse(token) else {
        return Some(if token.is_empty() { "no ticket".into() } else { "bad ticket".into() });
    };
    if (now - ts).abs() > SKEW {
        return Some(format!("ticket time off (tech {})", tech));
    }
    let (pk, state) = match row(tech) {
        Ok(Some(r)) => r,
        Ok(None) => return Some(format!("unregistered tech {}", tech)),
        Err(e) => return Some(format!("tech list unreadable ({})", e)),
    };
    if state != "active" {
        return Some(format!("cut tech {}", tech));
    }
    let (Some(pk), Some(sig)) = (sign::PublicKey::from_slice(&pk), sign::Signature::from_bytes(&sig).ok()) else {
        return Some(format!("bad key/sig (tech {})", tech));
    };
    if !sign::verify_detached(&sig, message(tech, target, ts).as_bytes(), &pk) {
        return Some(format!("signature mismatch (tech {})", tech));
    }
    None
}

/// None = 통과 · Some(글) = 거절. 고객 PC(target)로 가는 연결 요청마다 부른다.
pub async fn refuse(target: &str, token: &str) -> Option<&'static str> {
    let cfg = (*CFG).as_ref()?;
    let row = if cfg.path.is_empty() {
        Err("no path".to_owned())
    } else {
        match parse(token) {
            Some((tech, _, _)) => cached_row(&cfg.path, tech).await,
            None => Ok(None),
        }
    };
    let why = judge(target, token, now(), move |_| row)?;
    if cfg.enforce {
        log::info!("updesk tech gate: refused connect to {}: {}", target, why);
        Some(REFUSE)
    } else {
        log::info!("updesk tech gate (log only): would refuse connect to {}: {}", target, why);
        None
    }
}

async fn cached_row(path: &str, tech: &str) -> Result<Option<(Vec<u8>, String)>, String> {
    if let Ok(c) = CACHE.lock() {
        if let Some((v, at)) = c.get(tech) {
            if at.elapsed() < TTL {
                return Ok(v.clone());
            }
        }
    }
    match lookup(path, tech).await {
        Ok(v) => {
            if let Ok(mut c) = CACHE.lock() {
                if c.len() >= MAX_CACHE {
                    c.clear();
                }
                c.insert(tech.to_owned(), (v.clone(), Instant::now()));
            }
            Ok(v)
        }
        Err(e) => {
            log::warn!("updesk tech gate: tech list read failed: {}", e);
            Err("read failed".to_owned())
        }
    }
}

async fn lookup(path: &str, tech: &str) -> Result<Option<(Vec<u8>, String)>, sqlx::Error> {
    let mut opt = SqliteConnectOptions::from_str(&format!("sqlite://{}?mode=ro", path))?
        .busy_timeout(Duration::from_secs(2));
    opt.disable_statement_logging();
    let mut conn = SqliteConnection::connect_with(&opt).await?;
    let row = sqlx::query("select pk_hex, state from tech where id = ?")
        .bind(tech)
        .fetch_optional(&mut conn)
        .await?;
    let _ = conn.close().await;
    Ok(row.and_then(|r| {
        let pk: String = r.try_get(0).ok()?;
        let st: String = r.try_get(1).ok()?;
        Some((unhex(&pk)?, st))
    }))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn ticket(sk: &sign::SecretKey, tech: &str, target: &str, ts: i64) -> String {
        let sig = sign::sign_detached(message(tech, target, ts).as_bytes(), sk);
        let hex: String = sig.to_bytes().iter().map(|b| format!("{:02x}", b)).collect();
        format!("updesk-tech-v1:{}:{}:{}", tech, ts, hex)
    }

    #[test]
    fn judges_tickets() {
        let (pk, sk) = sign::gen_keypair();
        let (_, other) = sign::gen_keypair();
        let row = |st: &str| -> Result<Option<(Vec<u8>, String)>, String> { Ok(Some((pk.0.to_vec(), st.to_owned()))) };
        let t = ticket(&sk, "111222333", "999888777", 1000);
        assert_eq!(judge("999888777", &t, 1000, |_| row("active")), None, "등록·사용 중·서명 맞음 = 통과");
        assert!(judge("999888777", &t, 1000, |_| row("cut")).unwrap().starts_with("cut"), "끊김");
        assert!(judge("999888777", &t, 1000, |_| Ok(None)).unwrap().starts_with("unregistered"));
        assert!(judge("999888777", &t, 1000, |_| Err("x".into())).unwrap().starts_with("tech list unreadable"), "못 읽으면 거절");
        assert!(judge("111111111", &t, 1000, |_| row("active")).unwrap().starts_with("signature"), "다른 고객 PC 로 돌려쓰기");
        assert!(judge("999888777", &t, 1000 + SKEW + 1, |_| row("active")).unwrap().starts_with("ticket time"), "오래된 표");
        let forged = ticket(&other, "111222333", "999888777", 1000);
        assert!(judge("999888777", &forged, 1000, |_| row("active")).unwrap().starts_with("signature"), "남의 열쇠로 만든 표");
        assert_eq!(judge("999888777", "", 1000, |_| row("active")).unwrap(), "no ticket", "원본·옛 기사용");
        for bad in ["updesk-tech-v1:111222333:1000", "updesk-tech-v1:../x:1000:00", "x:111222333:1000:00",
                    &format!("{}:extra", t), &"a".repeat(300)] {
            assert_eq!(judge("999888777", bad, 1000, |_| row("active")).unwrap(), "bad ticket", "{}", bad);
        }
    }

    #[test]
    fn lookup_reads_key_and_state() {
        let dir = std::env::temp_dir().join(format!("updesk_tech_gate_{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("a.sqlite3").to_str().unwrap().to_owned();
        let rt = hbb_common::tokio::runtime::Runtime::new().unwrap();
        rt.block_on(async {
            let opt = SqliteConnectOptions::from_str(&format!("sqlite://{}?mode=rwc", path)).unwrap();
            let mut c = SqliteConnection::connect_with(&opt).await.unwrap();
            sqlx::query("create table tech (id text primary key, pk_hex text, state text)")
                .execute(&mut c).await.unwrap();
            sqlx::query("insert into tech values ('111222333', 'abcd', 'active'), ('222333444', 'zz', 'active')")
                .execute(&mut c).await.unwrap();
            assert_eq!(lookup(&path, "111222333").await.unwrap(), Some((vec![0xab, 0xcd], "active".to_owned())));
            assert_eq!(lookup(&path, "222333444").await.unwrap(), None, "열쇠가 hex 가 아니면 없는 것으로");
            assert_eq!(lookup(&path, "999999999").await.unwrap(), None);
            assert!(lookup("/nonexistent/x.sqlite3", "111222333").await.is_err(), "파일 없음 = 오류(→ 거절)");
        });
        let _ = std::fs::remove_dir_all(&dir);
    }
}
