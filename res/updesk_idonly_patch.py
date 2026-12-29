# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UPRO-D(고객) ID만 연결 패치 — 비밀번호 없이 연결 허락(중계 서버 문지기를 거친 연결만) · 일회용 비밀번호 칸 숨김 · 안내 글 '연결 ID' (12/29 강규진 주임) | @KEY: updesk_patch.py 끝(PART=main) · updesk_sciter_patch.py 끝(PART=sciter) 에서 runpy
"""고객용만. 관리자용(updesk_pro_patch.py)은 이 파일을 부르지 않는다 — 관리자 PC 는 지금처럼 비밀번호가 있어야 들어온다.

왜 안전한가(비밀번호 대신 지키는 것):
  · 고객 PC 로 오는 연결은 전부 우리 중계 서버(hbbs)를 거친다 — 직접 IP 접속·LAN 탐색은 updesk_patch.py 에서 끔(direct-server N · enable-lan-discovery N).
  · hbbs 문지기(infra/rustdesk/server_patch/updesk_tech_gate.rs · UPDESK_TECH_ENFORCE=1, 12/22 켬)가 구멍 뚫기·중계 두 요청 모두에서
    NEXUS 로그인 증표·원격 자리를 확인하고, 없으면 고객 PC 로 넘기지 않는다(원본 RustDesk 거절 12/22 실측).
  · 그래도 혹시 IP 로 바로 들어온 연결(username 이 IP)·원격 명령창(terminal)은 이 길을 타지 않고 원래대로 비밀번호를 요구한다.
"""
import pathlib

PART = globals().get("PART", "main")


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("patched", path, len(pairs))


TIP = "아래 연결 ID를 상담 기사에게 알려 주세요."
LABEL = "연결 ID"

if PART == "main":
    # ① 연결 허락 — 비밀번호 확인 앞에 한 갈래를 끼운다(이미 허락된 연결·클릭 승인 갈래 뒤)
    edit("src/server/connection.rs", [(
        "            } else if lr.password.is_empty() {\n"
        "                #[cfg(not(any(target_os = \"android\", target_os = \"ios\")))]\n"
        "                if should_use_terminal_os_login_scope(self.terminal, &lr.os_login.username) {\n",
        "            } else if !self.terminal && !crate::common::is_direct_ip_access(&lr.username) {\n"
        "                // UPRO-D(고객) ID만 연결(12/29 강규진 주임): 중계 서버 문지기가 NEXUS 로그인·원격 자리를 확인한 연결만 여기까지 온다\n"
        "                // (직접 IP 접속·LAN 탐색은 이 빌드에서 꺼짐 · res/updesk_idonly_patch.py 머리글). 비밀번호 없이 허락.\n"
        "                log::info!(\"upro-d id-only: authorized without password\");\n"
        "                if !self.send_logon_response_and_keep_alive().await {\n"
        "                    return false;\n"
        "                }\n"
        "                self.try_start_cm(lr.my_id.clone(), lr.my_name.clone(), self.authorized);\n"
        "            } else if lr.password.is_empty() {\n"
        "                #[cfg(not(any(target_os = \"android\", target_os = \"ios\")))]\n"
        "                if should_use_terminal_os_login_scope(self.terminal, &lr.os_login.username) {\n",
    )])
    # ② 안내 글(두 화면 공통 — 한국어 글 묶음) · 고객용 빌드에서만 바뀜
    edit("src/lang/ko.rs", [(
        '("desk_tip", "이 ID와 비밀번호로 데스크탑에 액세스할 수 있습니다."),',
        f'("desk_tip", "{TIP}"),',
    )])
    # ③ 64비트 화면 — 일회용 비밀번호 칸 숨김 · ID 이름 · 고객센터 칸 글(updesk_ui_patch.py 가 넣은 글)
    edit("flutter/lib/desktop/pages/desktop_home_page.dart", [
        ("      if (!isOutgoingOnly) buildPasswordBoard(context),\n",
         "      // UPRO-D(고객) ID만 연결: 일회용 비밀번호 칸 없음(12/29)\n"),
        ('                          translate("ID"),\n', f"                          '{LABEL}',\n"),
        ("ID와 비밀번호를 알려 주세요.'", "연결 ID를 알려 주세요.'"),
    ])
    print("UPRO-D id-only patch OK")
elif PART == "sciter":
    # ④ 32비트(옛 화면) — 한글은 \\uXXXX 로(updesk_sciter_patch.py esc 와 같은 까닭)
    def u(t):
        return "".join(c if ord(c) < 128 else "\\u%04X" % ord(c) for c in t)
    edit("src/ui/index.tis", [
        # 비밀번호 칸 없음 — 바깥쪽 조건이 거짓일 때와 같은 값(false)을 그린다
        ("{!outgoing_only && <PasswordArea />}", "{false && <PasswordArea />}"),
        ("            ID{svg_menu}", '            {"' + u(LABEL) + '"}{svg_menu}'),
        ('{"' + u("ID와 비밀번호를 알려 주세요.") + '"}', '{"' + u("연결 ID를 알려 주세요.") + '"}'),
    ])
    print("UPRO-D id-only sciter patch OK")
else:
    raise SystemExit(f"unknown PART {PART!r}")
