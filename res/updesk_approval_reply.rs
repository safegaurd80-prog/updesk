// @LAYER: 서비스(고객·기사 프로그램 안) | @PORT: 없음 | @ROLE: UP-Desk 새 PC 승인 — 승인 서버 답을 믿지 않고 아는 칸·아는 값만 골라 다시 만든다(크기·개수 상한) · ID 모양 검사 | @KEY: sanitize(path, text) / valid_id(id)
//! updesk_approval.rs 에서 나눈 파일(1파일 300줄 안팎 규칙). 화면으로 넘기는 값은 모두 여기를 거친다.
use hbb_common::serde_json::{self, Value};

pub(crate) const MAX_REPLY: usize = 256 * 1024;
pub(crate) const MAX_ITEMS: usize = 300;
pub(crate) const PERIODS: [u64; 4] = [1, 3, 6, 12];

fn state_json(state: &str) -> String {
    serde_json::json!({ "state": state }).to_string()
}

pub(crate) fn valid_id(id: &str) -> bool {
    (6..=30).contains(&id.len())
        && id
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
}

fn num(v: &Value, k: &str) -> u64 {
    v.get(k).and_then(Value::as_u64).unwrap_or(0)
}

/// 서버 답은 믿지 않는다 — 아는 칸·아는 값만 골라 다시 만든다(크기·개수 상한).
pub(crate) fn sanitize(path: &str, text: &str) -> String {
    if text.len() > MAX_REPLY {
        return state_json("bad_reply");
    }
    let Ok(v) = serde_json::from_str::<Value>(text) else {
        return state_json("bad_reply");
    };
    let state = v.get("state").and_then(Value::as_str).unwrap_or("");
    let period = num(&v, "period_months");
    let period = if PERIODS.contains(&period) { period } else { 0 };
    match path {
        "/v1/status" | "/v1/request" => {
            const OK: [&str; 7] = [
                "none",
                "pending",
                "approved",
                "expired",
                "rejected",
                "key_mismatch",
                "bad_request",
            ];
            if !OK.contains(&state) {
                return state_json("bad_reply");
            }
            serde_json::json!({
                "state": state,
                "period_months": period,
                "expires_at": num(&v, "expires_at"),
            })
            .to_string()
        }
        "/v1/tech/list" => {
            const OK: [&str; 3] = ["ok", "unregistered", "key_mismatch"];
            if !OK.contains(&state) {
                return state_json("bad_reply");
            }
            let items: Vec<Value> = v
                .get("items")
                .and_then(Value::as_array)
                .map(|a| {
                    a.iter()
                        .filter_map(|it| {
                            let id = it.get("id").and_then(Value::as_str)?;
                            if !valid_id(id) {
                                return None;
                            }
                            let p = num(it, "period_months");
                            Some(serde_json::json!({
                                "id": id,
                                "period_months": if PERIODS.contains(&p) { p } else { 0 },
                                "first_seen": num(it, "first_seen"),
                                "approved_at": num(it, "approved_at"),
                                "expires_at": num(it, "expires_at"),
                            }))
                        })
                        .take(MAX_ITEMS)
                        .collect()
                })
                .unwrap_or_default();
            serde_json::json!({ "state": state, "items": items }).to_string()
        }
        "/v1/tech/decide" => {
            const OK: [&str; 5] = [
                "ok",
                "unregistered",
                "not_found",
                "bad_request",
                "key_mismatch",
            ];
            if !OK.contains(&state) {
                return state_json("bad_reply");
            }
            state_json(state)
        }
        _ => state_json("bad_reply"),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn ids_are_checked() {
        assert!(valid_id("123456789"));
        assert!(!valid_id("12345"));
        assert!(!valid_id("12345 6789"));
        assert!(!valid_id("../../etc"));
    }

    #[test]
    fn replies_are_whitelisted() {
        assert!(sanitize("/v1/status", "not json").contains("bad_reply"));
        assert!(sanitize("/v1/status", r#"{"state":"hacked"}"#).contains("bad_reply"));
        let s = sanitize(
            "/v1/status",
            r#"{"state":"pending","period_months":7,"x":"y"}"#,
        );
        assert!(s.contains("pending") && s.contains("\"period_months\":0") && !s.contains("\"x\""));
        let l = sanitize(
            "/v1/tech/list",
            r#"{"state":"ok","items":[{"id":"123456789","period_months":3},{"id":"bad id"}]}"#,
        );
        assert!(l.contains("123456789") && !l.contains("bad id"));
    }
}
