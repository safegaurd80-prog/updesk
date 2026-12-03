# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UP-Desk 새 PC 승인 — 공통 알맹이(updesk_approval.rs)를 넣고, 화면이 부르는 기존 범용 통로(main_get_common/main_set_common)에 updesk-approval-* 항목만 잇는다 · 고객용·기사용 둘 다 | @KEY: updesk_patch.py · updesk_pro_patch.py 끝에서 runpy
# 2026-12-02 강규진 주임 "분담표대로 진행하고 64비트 먼저". 승인 서버 주소는 환경변수 UPDESK_APPROVAL_URL 로만 받는다(코드에 값 없음).
# 주소가 비어 있으면 알맹이는 "disabled" 만 돌려준다 → 화면은 지금과 똑같다(서버보다 먼저 만들어도 안전).
# 윈도우판에만 넣는다(다른 판 빌드에 영향 0).
import os, pathlib

url = os.environ.get("UPDESK_APPROVAL_URL", "").strip()
assert url == "" or (url.startswith("https://") and '"' not in url and "\\" not in url and len(url) < 200), \
    "UPDESK_APPROVAL_URL 은 비우거나 https:// 주소 하나(따옴표·역슬래시 금지)"

def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("approval patched", path, len(pairs))

# ① 알맹이 파일 — 주소 자리만 바꿔 넣는다
src = pathlib.Path("res/updesk_approval.rs").read_text(encoding="utf-8")
assert src.count('"__UPDESK_APPROVAL_URL__"') == 1, "updesk_approval.rs 주소 자리 표시가 없다"
pathlib.Path("src/updesk_approval.rs").write_text(src.replace('"__UPDESK_APPROVAL_URL__"', f'"{url}"'), encoding="utf-8")
print("approval core ->", "src/updesk_approval.rs", "(server url set)" if url else "(no server url -> off)")  # ASCII only: Windows runner console is cp1252
pathlib.Path("src/updesk_approval_reply.rs").write_text(
    pathlib.Path("res/updesk_approval_reply.rs").read_text(encoding="utf-8"), encoding="utf-8")
print("approval reply ->", "src/updesk_approval_reply.rs")

# ② 모듈 등록
edit("src/lib.rs", [
    ("/// cbindgen:ignore\npub mod common;\n",
     "/// cbindgen:ignore\npub mod common;\n#[cfg(windows)]\npub mod updesk_approval;\n#[cfg(windows)]\nmod updesk_approval_reply;\n"),
])

# ③ 화면 ↔ 알맹이 — 새 연결 함수를 만들지 않고 기존 범용 통로 맨 앞에서 우리 항목만 가로챈다(연결 코드 다시 만들 필요 없음)
edit("src/flutter_ffi.rs", [
    ("pub fn main_get_common(key: String) -> String {\n",
     "pub fn main_get_common(key: String) -> String {\n"
     "    #[cfg(windows)]\n"
     "    if let Some(v) = crate::updesk_approval::get(&key) {\n"
     "        return v;\n"
     "    }\n"),
    ("pub fn main_set_common(_key: String, _value: String) {\n",
     "pub fn main_set_common(_key: String, _value: String) {\n"
     "    #[cfg(windows)]\n"
     "    if crate::updesk_approval::set(&_key, &_value) {\n"
     "        return;\n"
     "    }\n"),
])
print("UP-Desk approval core patch OK")
