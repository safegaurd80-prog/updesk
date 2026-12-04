// @LAYER: 서비스(기사용 UP-Desk Pro 안) | @PORT: 없음(중계 서버 21116 연결 요청에 실림) | @ROLE: 기사 PC 「내 PC 표」 — 고객 PC 에 연결할 때 이 PC 고유 열쇠로 (내 ID·연결할 고객 PC ID·시각)에 서명해 연결 요청의 token 칸에 싣는다 · 중계 서버 기사 PC 문지기가 확인 | @KEY: ticket(peer, token)
//! 2026-12-04 강규진 주임 "그럼 기사PC 그렇게 진행시켜줘" — 등록된 기사 PC 만 연결(총판과 틀어지면 NEXUS 에서 끊기).
//! 확인하는 쪽 = server_patch/updesk_tech_gate.rs (글 모양을 바꾸면 두 파일을 같이 바꾼다 — 그물 tests/test_updesk_tech_pc_guard.py).
//! 열쇠 = 중계 서버에 등록된 이 PC 고유 열쇠(Config::get_key_pair — 고객 승인 요청 서명과 같은 열쇠).
//! 표를 못 만들면(ID·열쇠 준비 전) 원래 token 을 그대로 쓴다 → 막기 켬이면 서버가 거절 글을 보낸다.
use hbb_common::{config::Config, log, sodiumoxide::crypto::sign};
use std::time::{SystemTime, UNIX_EPOCH};

const PREFIX: &str = "updesk-tech-v1:";

pub fn ticket(peer: &str, token: &str) -> String {
    match make(peer) {
        Some(t) => t,
        None => {
            // 값(열쇠·서명)은 남기지 않는다.
            log::warn!("updesk tech ticket not made (id or key not ready)");
            token.to_owned()
        }
    }
}

fn valid_id(s: &str) -> bool {
    (6..=30).contains(&s.len()) && s.chars().all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-')
}

fn make(peer: &str) -> Option<String> {
    let id = Config::get_id();
    if !valid_id(&id) {
        return None;
    }
    let (sk, _) = Config::get_key_pair();
    let sk = sign::SecretKey::from_slice(&sk)?;
    let ts = SystemTime::now().duration_since(UNIX_EPOCH).ok()?.as_secs();
    let msg = format!("updesk-tech-v1\n{}\n{}\n{}", id, peer, ts);
    let sig = sign::sign_detached(msg.as_bytes(), &sk);
    let hex: String = sig.as_ref().iter().map(|b| format!("{:02x}", b)).collect();
    Some(format!("{}{}:{}:{}", PREFIX, id, ts, hex))
}
