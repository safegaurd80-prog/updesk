// @LAYER: 서비스(고객·기사 프로그램 안) | @PORT: 승인 서버(빌드 때 UPDESK_APPROVAL_URL) | @ROLE: UP-Desk 새 PC 승인 — 이 PC 고유 열쇠로 서명해 승인 서버에 상태를 묻고 기간 요청·기사 목록·승인/거절/취소를 보낸다 · 화면은 main_get_common/main_set_common 의 updesk-approval-* 항목으로만 부른다 | @KEY: get(key)/set(key, value)
//! 2026-12-02 강규진 주임 결정(스케치 docs/HANDOVER/스케치_UP-Desk_새PC승인_20261130.md):
//! 처음 켠 PC 는 우리가 승인해야 기사와 연결 · 유효기간 1·3·6·12개월(고객 PC 에서 고름) · 기사 확인 = 등록된 기사 PC.
//! 막는 일은 중계 서버가 한다. 이 파일은 묻고 보내기만 한다.
//! 승인 서버 주소가 비었거나 https 가 아니면 모든 항목이 "disabled" — 화면은 지금과 똑같이 보인다.
use crate::updesk_approval_reply::{sanitize, valid_id, PERIODS};
use hbb_common::{
    anyhow::anyhow,
    bail,
    config::Config,
    log,
    rand::{self, RngCore},
    serde_json::{self, Map, Value},
    sodiumoxide::crypto::sign,
    tokio, ResultType,
};
use std::{
    collections::HashMap,
    sync::{Mutex, OnceLock},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

// 빌드 패치(res/updesk_approval_patch.py)가 환경변수 값으로 바꾼다. 코드에 주소를 적지 않는다.
const BASE_URL: &str = "__UPDESK_APPROVAL_URL__";
const PREFIX: &str = "updesk-approval-";
const FRESH: Duration = Duration::from_secs(15);
const HTTP_TIMEOUT: Duration = Duration::from_secs(10);
const FILTERS: [&str; 3] = ["pending", "approved", "expired"];
const ACTIONS: [&str; 3] = ["approve", "reject", "cancel"];

struct Slot {
    json: String,
    at: Option<Instant>,
    busy: bool,
}

fn cache() -> &'static Mutex<HashMap<String, Slot>> {
    static C: OnceLock<Mutex<HashMap<String, Slot>>> = OnceLock::new();
    C.get_or_init(|| Mutex::new(HashMap::new()))
}

fn enabled() -> bool {
    let u = BASE_URL.trim();
    u.starts_with("https://") && u.len() > "https://".len() && !u.contains("__UPDESK")
}

fn state_json(state: &str) -> String {
    serde_json::json!({ "state": state }).to_string()
}

fn hex(b: &[u8]) -> String {
    b.iter().map(|x| format!("{:02x}", x)).collect()
}

/// 서명할 글 — 키 이름 순으로 "k=v" 를 '&' 로 잇는다(서버도 같은 규칙으로 다시 만든다).
fn canonical(extra: &Map<String, Value>) -> String {
    let mut keys: Vec<&String> = extra.keys().collect();
    keys.sort();
    keys.iter()
        .map(|k| {
            let v = match &extra[k.as_str()] {
                Value::String(s) => s.clone(),
                other => other.to_string(),
            };
            format!("{}={}", k, v)
        })
        .collect::<Vec<_>>()
        .join("&")
}

/// 화면이 읽을 값. 승인 서버를 안 쓰는 빌드면 None 이 아니라 "disabled" 를 돌려준다.
pub fn get(key: &str) -> Option<String> {
    let name = key.strip_prefix(PREFIX)?;
    if !enabled() {
        return Some(state_json("disabled"));
    }
    if name == "status" {
        return Some(read_or_refresh("status", "/v1/status", Map::new()));
    }
    if let Some(filter) = name.strip_prefix("list-") {
        if !FILTERS.contains(&filter) {
            return Some(state_json("bad_request"));
        }
        let mut m = Map::new();
        m.insert("filter".into(), Value::from(filter));
        return Some(read_or_refresh(name, "/v1/tech/list", m));
    }
    if name == "decide-result" {
        return Some(peek("decide-result"));
    }
    Some(state_json("bad_request"))
}

/// 화면이 보내는 값. 우리 항목이면 true(원래 함수는 더 진행하지 않는다).
pub fn set(key: &str, value: &str) -> bool {
    let Some(name) = key.strip_prefix(PREFIX) else {
        return false;
    };
    if !enabled() {
        return true;
    }
    match name {
        "request" => {
            let Some(period) = value
                .trim()
                .parse::<u64>()
                .ok()
                .filter(|p| PERIODS.contains(p))
            else {
                put("status", state_json("bad_request"));
                return true;
            };
            let mut m = Map::new();
            m.insert("period_months".into(), Value::from(period));
            run_into("status", "/v1/request", m);
        }
        "decide" => {
            let (action, target) = value.split_once(':').unwrap_or(("", ""));
            if !ACTIONS.contains(&action) || !valid_id(target) {
                put("decide-result", state_json("bad_request"));
                return true;
            }
            let mut m = Map::new();
            m.insert("action".into(), Value::from(action));
            m.insert("target".into(), Value::from(target));
            put("decide-result", state_json("loading"));
            run_into("decide-result", "/v1/tech/decide", m);
        }
        "refresh" => {
            if let Ok(mut c) = cache().lock() {
                for s in c.values_mut() {
                    s.at = None;
                }
            }
        }
        _ => {}
    }
    true
}

fn peek(slot: &str) -> String {
    cache()
        .lock()
        .ok()
        .and_then(|c| c.get(slot).map(|s| s.json.clone()))
        .unwrap_or_else(|| state_json("none_yet"))
}

fn put(slot: &str, json: String) {
    if let Ok(mut c) = cache().lock() {
        let e = c.entry(slot.to_owned()).or_insert(Slot {
            json: String::new(),
            at: None,
            busy: false,
        });
        e.json = json;
        e.at = Some(Instant::now());
    }
}

/// 새 값이면 바로 돌려주고, 오래됐으면 뒤에서 한 번만 다시 묻는다(같은 질문을 겹쳐 보내지 않음).
fn read_or_refresh(slot: &str, path: &'static str, extra: Map<String, Value>) -> String {
    let Ok(mut c) = cache().lock() else {
        return state_json("error");
    };
    let e = c.entry(slot.to_owned()).or_insert(Slot {
        json: state_json("loading"),
        at: None,
        busy: false,
    });
    let stale = e.at.map(|t| t.elapsed() > FRESH).unwrap_or(true);
    if stale && !e.busy {
        e.busy = true;
        let slot = slot.to_owned();
        std::thread::spawn(move || {
            let json = fetch(path, extra);
            if let Ok(mut c) = cache().lock() {
                if let Some(e) = c.get_mut(&slot) {
                    e.json = json;
                    e.at = Some(Instant::now());
                    e.busy = false;
                }
            }
        });
    }
    e.json.clone()
}

fn run_into(slot: &str, path: &'static str, extra: Map<String, Value>) {
    let slot = slot.to_owned();
    std::thread::spawn(move || {
        let json = fetch(path, extra);
        put(&slot, json);
        // 결정·요청 뒤에는 목록·상태를 새로 묻게 한다.
        if let Ok(mut c) = cache().lock() {
            for (k, s) in c.iter_mut() {
                if k != &slot {
                    s.at = None;
                }
            }
        }
    });
}

fn fetch(path: &str, extra: Map<String, Value>) -> String {
    match fetch_inner(path, extra) {
        Ok(v) => v,
        Err(e) => {
            // 값(열쇠·서명)은 남기지 않고 어디서 실패했는지만 남긴다.
            log::warn!("updesk approval {} failed: {}", path, e);
            state_json("unreachable")
        }
    }
}

fn fetch_inner(path: &str, mut extra: Map<String, Value>) -> ResultType<String> {
    // ui_interface::get_id 는 flutter 판에만 있다 — 32비트(sciter) 판도 같은 값을 쓰도록 그 몸통을 그대로 옮김
    #[cfg(any(target_os = "android", target_os = "ios"))]
    let id = Config::get_id();
    #[cfg(not(any(target_os = "android", target_os = "ios")))]
    let id = crate::ipc::get_id();
    if !valid_id(&id) {
        bail!("local id not ready");
    }
    let (sk, pk) = Config::get_key_pair();
    let sk = sign::SecretKey::from_slice(&sk).ok_or_else(|| anyhow!("key pair not ready"))?;
    let ts = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
    let mut nb = [0u8; 16];
    rand::thread_rng().fill_bytes(&mut nb);
    let nonce = hex(&nb);
    let msg = format!(
        "updesk-approval-v1\n{}\n{}\n{}\n{}\n{}",
        path,
        id,
        ts,
        nonce,
        canonical(&extra)
    );
    let sig = sign::sign_detached(msg.as_bytes(), &sk);
    extra.insert("id".into(), Value::from(id));
    extra.insert("ts".into(), Value::from(ts));
    extra.insert("nonce".into(), Value::from(nonce));
    extra.insert("pk".into(), Value::from(hex(&pk)));
    extra.insert("sig".into(), Value::from(hex(sig.as_ref())));
    let url = format!("{}{}", BASE_URL.trim().trim_end_matches('/'), path);
    let body = Value::Object(extra).to_string();
    let rt = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()?;
    let text = rt.block_on(async {
        tokio::time::timeout(
            HTTP_TIMEOUT,
            crate::common::post_request(url, body, "Content-Type: application/json"),
        )
        .await
    })??;
    Ok(sanitize(path, &text))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn canonical_is_sorted_and_stable() {
        let mut m = Map::new();
        m.insert("target".into(), Value::from("123456789"));
        m.insert("action".into(), Value::from("approve"));
        assert_eq!(canonical(&m), "action=approve&target=123456789");
        assert_eq!(canonical(&Map::new()), "");
    }
}
