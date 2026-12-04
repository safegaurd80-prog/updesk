# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UP-Desk Pro(기사용)에만 「내 PC 표」(updesk_tech_ticket.rs)를 넣고, 연결 요청 두 자리(구멍 뚫기·중계)의 token 칸을 표로 바꾼다 | @KEY: updesk_pro_patch.py 끝에서 runpy
# 2026-12-04 강규진 주임 "그럼 기사PC 그렇게 진행시켜줘". 고객용(updesk_patch.py)에는 넣지 않는다 — 고객 PC 는 연결을 받기만 한다.
# 함수 맨 앞에서 token 을 표로 바꿔 두므로, 원본의 "token 이 있으면 중계 서버와 암호 통로를 연다" 규칙이 그대로 적용된다(표가 맨글로 가지 않음).
import pathlib, shutil


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("tech ticket patched", path, len(pairs))


shutil.copyfile("res/updesk_tech_ticket.rs", "src/updesk_tech_ticket.rs")
print("tech ticket ->", "src/updesk_tech_ticket.rs")
edit("src/lib.rs", [("/// cbindgen:ignore\npub mod common;\n", "/// cbindgen:ignore\npub mod common;\npub mod updesk_tech_ticket;\n")])
edit("src/client.rs", [
    # ① 구멍 뚫기 요청(_start_inner) — token 을 처음 쓰기 바로 앞
    ("        let switch_code = interface.get_switch_code();\n        let legacy_secure = ",
     "        let token = crate::updesk_tech_ticket::ticket(&peer, &token);\n"
     "        let switch_code = interface.get_switch_code();\n        let legacy_secure = "),
    # ② 중계 요청(request_relay) — 세 번 시도 앞에서 한 번 만든다
    ("        let mut succeed = false;\n        let mut uuid = \"\".to_owned();\n        let mut ipv4 = true;\n",
     "        let mut succeed = false;\n        let mut uuid = \"\".to_owned();\n        let mut ipv4 = true;\n"
     "        let token_ticket = crate::updesk_tech_ticket::ticket(peer, token);\n"
     "        let token = token_ticket.as_str();\n"),
])
print("UP-Desk Pro tech ticket patch OK")
