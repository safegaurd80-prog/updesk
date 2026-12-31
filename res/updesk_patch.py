# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UPRO-D(고객) 빌드 패치 — 우리 서버·열쇠(환경변수)·보이는 이름·정책(받기 전용·1회용 번호·설정 잠금·설치 끔)·파일 속성·아이콘 · 새 PC 승인 없음(12/10) | @KEY: python3 res/updesk_patch.py (보관함 safegaurd80-prog/updesk 의 res/ 에 둔다)
# res/updesk_patch.py — UP-Desk 빌드 패치(빌드 러너에서 1회 실행). 값은 환경변수로만 받는다. 이 파일에 값 없음.
import os, pathlib, shutil
host = os.environ["UPDESK_RELAY_HOST"].strip()
key  = os.environ["UPDESK_PUB_KEY"].strip()
assert host and key and '"' not in host + key, "UPDESK_RELAY_HOST / UPDESK_PUB_KEY 비었거나 따옴표 포함"

def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("patched", path, len(pairs))

# ① 서버 주소·공개키·앱 이름 상수 — 공개 릴레이(rs-ny.rustdesk.com) 자체가 바이너리에서 사라진다
edit("libs/hbb_common/src/config.rs", [
    ('pub const RENDEZVOUS_SERVERS: &[&str] = &["rs-ny.rustdesk.com"];',
     f'pub const RENDEZVOUS_SERVERS: &[&str] = &["{host}"];'),
    ('pub const RS_PUB_KEY: &str = "OeVuKk5nlHiXp+APNn0Y3pC1Iwpwn44JGqrQCsWqmBw=";',
     f'pub const RS_PUB_KEY: &str = "{key}";'),
    ('RwLock::new("RustDesk".to_owned())', 'RwLock::new("UP-Desk".to_owned())'),
])

# ② 정책 강제 — 프로세스 시작 직후 load_custom_client() 첫 줄에 박는다(core_main.rs:36 에서 호출됨)
BLOCK = '''pub fn load_custom_client() {
    // ── UP-Desk 고정(빌드 시 박힘 · 사용자 변경 불가): 우리 릴레이만 · 1회용 코드만 · 수신 전용 · 설정화면 숨김
    {
        let host = "__H__";
        let key = "__K__";
        let fixed = [
            ("custom-rendezvous-server", host), ("relay-server", host), ("key", key),
            ("approve-mode", "password"),                       // 승인 = 비밀번호로만
            ("verification-method", "use-temporary-password"),  // 비밀번호 = 1회용(임시)만 → 고정 비번 기능 자체 OFF
            ("allow-remote-config-modification", "N"),          // 원격에서 설정 변경 금지
            ("direct-server", "N"),                             // 직접 IP 접속 OFF
            ("enable-lan-discovery", "N"),                      // LAN 탐색 OFF
            ("enable-check-update", "N"),                       // 공식 업데이트 확인 OFF(우리 배포본이 덮이면 안 됨)
        ];
        let mut o = config::OVERWRITE_SETTINGS.write().unwrap();
        let mut l = config::OVERWRITE_LOCAL_SETTINGS.write().unwrap();
        for (k, v) in fixed {
            o.insert(k.to_owned(), v.to_owned());
            l.insert(k.to_owned(), v.to_owned());
        }
        drop(o);
        drop(l);
        let mut h = config::HARD_SETTINGS.write().unwrap();
        for (k, v) in [("conn-type", "incoming"), ("disable-settings", "Y"), ("disable-account", "Y"),
                       ("disable-installation", "Y")] {   // 설치 기능 끔 — 실행만 쓴다(--install·--silent-install·--update 무시)
            h.insert(k.to_owned(), v.to_owned());
        }
        drop(h);
        // 처음 테마 = 라이트(고객이 설정 → 일반 → 테마에서 다크로 바꿀 수 있음 · 덮어쓰기 아님)
        config::DEFAULT_LOCAL_SETTINGS.write().unwrap().insert("theme".to_owned(), "light".to_owned());
        // "RustDesk 제공" 글자 숨김(누르면 rustdesk.com 이 열리던 것 · 저작권 안내는 '정보' 화면·파일 속성에 남음)
        config::BUILTIN_SETTINGS.write().unwrap().insert("hide-powered-by-me".to_owned(), "Y".to_owned());
    }
'''.replace("__H__", host).replace("__K__", key)
edit("src/common.rs", [("pub fn load_custom_client() {\n", BLOCK)])

# ③ 윈도우 파일 속성(우클릭 → 속성 → 자세히) · 원본 파일 이름에 64bit(이 빌드는 64비트 전용 — 2026-11-24 강규진 주임)
#    설명만 한글 「UPRO-D(고객)」(12/15 강규진 주임 — 작업표시줄 오른쪽 클릭 메뉴가 이 칸을 보여 준다 · Runner.rc 는 #pragma code_page(65001))
edit("flutter/windows/runner/Runner.rc", [
    ('VALUE "FileDescription", "RustDesk Remote Desktop" "\\0"', 'VALUE "FileDescription", "UPRO-D(고객)" "\\0"'),
    ('VALUE "InternalName", "rustdesk" "\\0"',                   'VALUE "InternalName", "UPRO-D-Customer" "\\0"'),
    ('VALUE "OriginalFilename", "rustdesk.exe" "\\0"',           'VALUE "OriginalFilename", "UPRO-D-Customer-64bit.exe" "\\0"'),
    ('VALUE "ProductName", "RustDesk" "\\0"',                    'VALUE "ProductName", "UPRO-D(Customer)" "\\0"'),
])
# ④ 받는 파일(겉포장) 속성 — 손님이 우클릭 → 속성에서 보는 이름(11/19 실기에서 RustDesk 로 나왔던 곳) · 저작권 줄은 그대로(AGPL 표기)
edit("libs/portable/Cargo.toml", [
    ('ProductName = "RustDesk"',                   'ProductName = "UPRO-D(Customer)"'),
    ('OriginalFilename = "rustdesk.exe"',          'OriginalFilename = "UPRO-D-Customer-64bit.exe"'),
    ('FileDescription = "RustDesk Remote Desktop"', 'FileDescription = "UPRO-D(Customer) Remote Support"'),
])
# ④-1 풀리는 폴더 — %LOCALAPPDATA%\\rustdesk → updesk(2026-11-25) → upro-d(2026-12-15 강규진 주임). 같은 자리면 윈도우가 그 자리의 옛 이름(UP-Desk Remote Support)을
#      기억해 작업표시줄에 보여 준다 · 원격 번호·설정은 %APPDATA%\\UP-Desk 라 안 바뀜
edit("libs/portable/src/main.rs", [
    ("dir.join(app_dir_name(&reader.exe))", 'dir.join(app_dir_name(&reader.exe).replace("rustdesk", "upro-d"))'),
])

# ⑤ 아이콘 — res/updesk/ 의 우리 아이콘으로 덮는다(원본 파일은 저장소에서 안 바꿈 → 공식 동기화 때 충돌 없음)
for src, dsts in {
    "res/updesk/icon.ico":      ["res/icon.ico", "flutter/windows/runner/resources/app_icon.ico"],  # 받는 파일·실행 창·작업 표시줄
    "res/updesk/tray-icon.ico": ["res/tray-icon.ico"],                                              # 알림 영역(시계 옆)
    "res/updesk/icon.png":      ["res/icon.png", "flutter/assets/icon.png"],                        # 프로그램 안 작은 아이콘
}.items():
    assert pathlib.Path(src).is_file(), f"아이콘 파일 없음: {src}"
    for d in dsts:
        shutil.copyfile(src, d); print("icon", src, "->", d)
# ⑥ 화면 모양(제목줄·색·첫 화면) — 따로 둔 파일(원본 글이 바뀌면 거기서 멈춤)
import runpy
runpy.run_path("res/updesk_ui_patch.py")
# ⑦ 창 동작(설정 → 홈 전환 순서) — 따로 둔 파일
runpy.run_path("res/updesk_window_patch.py")
# ⑧ 키 넣기(Caps Lock 때문에 한글이 낱자로 찍히던 것) — 따로 둔 파일
runpy.run_path("res/updesk_input_patch.py")
# ⑧-1 글씨체 나눔고딕 — 2026-12-15 강규진 주임 "고객용도 관리자용처럼": 제목 = 아주 굵게 · 나머지 = 굵게 (64비트만 · 32비트는 옛 화면 엔진이라 글씨 파일을 못 넣음)
runpy.run_path("res/updesk_font_patch.py")
# ⑨ 새 PC 승인 — 2026-12-10 강규진 주임(김주하 대표님 회의): 고객용은 받아서 실행하면 바로 사용(승인 없음) → 넣지 않는다.
#    (updesk_approval_patch.py·updesk_approval_ui_patch.py 는 보관만 — 다시 쓰려면 runpy 두 줄을 되살린다)
# ⑩ 보이는 이름 UPRO-D(고객) — 창 제목·알림 영역(안쪽 이름은 그대로 · 따로 둔 파일)
runpy.run_path("res/updesk_name_patch.py", init_globals={"DISPLAY_NAME": "UPRO-D(고객)"})
# ⑪ ID만 연결 — 비밀번호 없이(중계 서버 문지기를 거친 연결만) · 비밀번호 칸 숨김(12/29 강규진 주임 · 따로 둔 파일)
runpy.run_path("res/updesk_idonly_patch.py", init_globals={"PART": "main"})
# ⑫ 언어는 한국어·영어 둘만(12/31 강규진 주임 · 따로 둔 파일)
runpy.run_path("res/updesk_lang_patch.py")
print("UPRO-D customer patch OK")  # 기록 글은 영문만(윈도우 빌드 콘솔이 한글을 못 찍어 멈춤 · 12/10)
