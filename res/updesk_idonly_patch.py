# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UPRO-D(고객) ID만 연결 패치 — 비밀번호 없이 연결 허락(중계 서버 문지기를 거친 연결만) · 일회용 비밀번호 칸 숨김 · 첫 화면 새 모양·시작 효과(64비트) (12/29·12/30 강규진 주임) | @KEY: updesk_patch.py 끝(PART=main) · updesk_sciter_patch.py 끝(PART=sciter) 에서 runpy
"""고객용만. 관리자용(updesk_pro_patch.py)은 이 파일을 부르지 않는다 — 관리자 PC 는 지금처럼 비밀번호가 있어야 들어온다.

왜 안전한가(비밀번호 대신 지키는 것):
  · 고객 PC 로 오는 연결은 전부 우리 중계 서버(hbbs)를 거친다 — 직접 IP 접속·LAN 탐색은 updesk_patch.py 에서 끔(direct-server N · enable-lan-discovery N).
  · hbbs 문지기(infra/rustdesk/server_patch/updesk_tech_gate.rs · UPDESK_TECH_ENFORCE=1, 12/22 켬)가 구멍 뚫기·중계 두 요청 모두에서
    NEXUS 로그인 증표·원격 자리를 확인하고, 없으면 고객 PC 로 넘기지 않는다(원본 RustDesk 거절 12/22 실측).
  · 그래도 혹시 IP 로 바로 들어온 연결(username 이 IP)·원격 명령창(terminal)은 이 길을 타지 않고 원래대로 비밀번호를 요구한다.
"""
import pathlib
import shutil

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
WAIT = "기사 연결을 기다리는 중"
STEPS = ("위 번호를 상담 기사에게 불러 주세요", "기사가 연결하면 화면이 공유됩니다", "끝나면 이 창을 닫으면 됩니다")
# 첫 화면 글 번역 열쇠(영어) → 한국어 — 언어를 영어로 고르면 열쇠 글이 그대로(영어) 나온다(12/31 강규진 주임 "한국어랑 영어만")
# 32비트 첫 화면(updesk_sciter_hero_patch.py)도 같은 열쇠를 쓴다 — 한쪽만 바꾸지 말 것
EN_KO = (("Connection ID", LABEL),
         ("Tell the technician this number", STEPS[0]),
         ("Then your screen is shared", STEPS[1]),
         ("Close this window when done", STEPS[2]),
         ("UHDPRO Customer Center", "UHDPRO 고객센터"))  # "Skip" 은 원본 ko.rs 에 이미 "건너뛰기" 로 있음

# 64비트 첫 화면 위젯 두 개(State 클래스 안 — context 는 State 의 것)
HERO = """  // UPRO-D(고객) 첫 화면(12/30 강규진 주임): 가운데 큰 연결 ID · 빨간 짧은 줄 · 1·2·3 안내
  Widget buildUprodHero(BuildContext context) {
    final model = gFFI.serverModel;
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final fg = Theme.of(context).textTheme.titleLarge?.color;
    Widget step(String n, String t) => Row(children: [
          Container(
              width: 22,
              height: 22,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                  color: isDark ? MyTheme.accent : const Color(0xFF111111),
                  shape: BoxShape.circle),
              child: Text(n,
                  style: const TextStyle(
                      color: Colors.white,
                      fontSize: 12.5,
                      fontWeight: FontWeight.w800))),
          const SizedBox(width: 8),
          Expanded(child: Text(t, style: TextStyle(fontSize: 14, color: fg))),
        ]).marginOnly(bottom: 7);
    return Padding(
      padding: const EdgeInsets.fromLTRB(18, 22, 18, 4),
      child: Column(children: [
        Text(translate('Connection ID'),
            style: TextStyle(fontSize: 14, color: fg?.withOpacity(0.55))),
        GestureDetector(
          onDoubleTap: () {
            Clipboard.setData(ClipboardData(text: model.serverId.text));
            showToast(translate("Copied"));
          },
          child: ValueListenableBuilder<TextEditingValue>(
            valueListenable: model.serverId,
            builder: (_, v, __) => FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(v.text,
                    style: TextStyle(
                        fontSize: 44, fontWeight: FontWeight.w900, color: fg))),
          ),
        ),
        Container(
            width: 50,
            height: 4,
            margin: const EdgeInsets.only(top: 8, bottom: 16),
            decoration: BoxDecoration(
                color: MyTheme.accent, borderRadius: BorderRadius.circular(2))),
        step('1', translate('Tell the technician this number')),
        step('2', translate('Then your screen is shared')),
        step('3', translate('Close this window when done')),
      ]),
    );
  }

  // UPRO-D(고객) 시작 효과(12/30 강규진 주임): 홈페이지 시작 장면을 녹화한 움직이는 그림(한 번만 · 'WELCOME TO UHDPRO.AI' 에서 멈춤) · 건너뛰기
  Widget buildUprodIntro() {
    if (!_uprodIntroTimer) {
      _uprodIntroTimer = true;
      // 안전장치: 그림이 끝까지 안 가도 20초 뒤엔 연결 ID 화면으로(시계로 자르지 않고 아래 마지막 장면 기준으로 닫음)
      Future.delayed(const Duration(milliseconds: 20000), () {
        if (mounted && _uprodIntroOn) setState(() => _uprodIntroOn = false);
      });
    }
    return Container(
      color: Colors.black,
      child: Stack(fit: StackFit.expand, children: [
        Image.asset('assets/upro_intro.webp',
            fit: BoxFit.cover,
            gaplessPlayback: true, frameBuilder: (_, child, frame, __) {
          // 마지막 장면(106장 중 106번째 = 'WELCOME TO UHDPRO.AI')이 실제로 화면에 나온 뒤 2초 보여 주고 닫음 — PC가 느려도 잘리지 않게
          if (frame == 105) {
            Future.delayed(const Duration(milliseconds: 2000), () {
              if (mounted && _uprodIntroOn) setState(() => _uprodIntroOn = false);
            });
          }
          return child;
        }, errorBuilder: (_, __, ___) {
          // 그림을 못 읽으면 바로 연결 ID 화면으로(검은 화면에 묶어 두지 않음)
          WidgetsBinding.instance.addPostFrameCallback((_) {
            if (mounted && _uprodIntroOn) setState(() => _uprodIntroOn = false);
          });
          return const SizedBox.shrink();
        }),
        Positioned(
            right: 12,
            bottom: 12,
            child: TextButton(
              onPressed: () => setState(() => _uprodIntroOn = false),
              style: TextButton.styleFrom(
                  foregroundColor: const Color(0xFF7FE3FF),
                  side: const BorderSide(color: Color(0xFF2F6FE0)),
                  shape: const StadiumBorder(),
                  padding:
                      const EdgeInsets.symmetric(horizontal: 14, vertical: 6)),
              child: Text('${translate('Skip')} ›', style: const TextStyle(fontSize: 13)),
            )),
      ]),
    );
  }

  // UPRO-D(고객) 고객센터 회색 줄(12/30) — 예전 고객센터 칸(buildUpdeskSupportCard) 대신
  Widget buildUprodSupportBar() {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    final fg = Theme.of(context).textTheme.titleLarge?.color;
    return Container(
      width: double.infinity,
      margin: const EdgeInsets.fromLTRB(16, 8, 16, 16),
      padding: const EdgeInsets.fromLTRB(12, 9, 12, 9),
      decoration: BoxDecoration(
          color: isDark ? const Color(0xFF232428) : const Color(0xFFF4F5F7),
          borderRadius: BorderRadius.circular(9)),
      child: Row(children: [
        Expanded(
            child: Text(translate('UHDPRO Customer Center'),
                style: TextStyle(fontSize: 12, color: fg?.withOpacity(0.6)))),
        const Text('1666-4331',
            style: TextStyle(
                color: MyTheme.accent,
                fontWeight: FontWeight.w900,
                fontSize: 16)),
      ]),
    );
  }

"""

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
    # ⑤ 64비트 첫 화면 새 모양(12/30 강규진 주임 — A안+B안 합친 안 · docs/preview/UPRO-D_고객창_디자인합침_예상_20261230.png)
    #    가운데 큰 연결 ID + 빨간 짧은 줄 + 1·2·3 안내 · 회색 고객센터 줄 · 톱니바퀴(같은 메뉴)는 아래 상태 줄 오른쪽
    edit("src/lang/ko.rs", [('("Ready", "준비 완료"),', f'("Ready", "{WAIT}"),'
                              + "".join(f'\n        ("{k}", "{v}"),' for k, v in EN_KO))])
    edit("flutter/lib/desktop/pages/desktop_home_page.dart", [
        ("      buildTip(context),\n      if (!isOutgoingOnly) buildIDBoard(context),\n",
         "      buildUprodHero(context),  // UPRO-D(고객) 12/30: 제목·안내 글·ID 상자 대신\n"),
        ("        OnlineStatusWidget(\n          onSvcStatusChanged: () {",
         "        Row(children: [Expanded(child: OnlineStatusWidget(\n          onSvcStatusChanged: () {"),
        ("        ).marginOnly(bottom: 6, right: 6)\n      ]);",
         "        )), buildPopupMenu(context)]).marginOnly(bottom: 6, right: 6)\n      ]);"),
        ("              Icons.more_vert_outlined,", "              Icons.settings_outlined,"),
        ("      return buildUpdeskSupportCard();\n", "      return buildUprodSupportBar();\n"),
        ("  buildRightPane(BuildContext context) {\n", HERO + "  buildRightPane(BuildContext context) {\n"),
        # 시작 효과 — 왼쪽 창 위에 덮었다가 마지막 장면이 나오고 2초 뒤(또는 건너뛰기) 걷힘
        ("  final _leftPaneScrollController = ScrollController();\n",
         "  final _leftPaneScrollController = ScrollController();\n"
         "  bool _uprodIntroOn = true; // UPRO-D(고객) 시작 효과(12/30)\n"
         "  bool _uprodIntroTimer = false;\n"),
        ("            if (isOutgoingOnly)\n              Positioned(\n                bottom: 6,\n",
         "            if (_uprodIntroOn) Positioned.fill(child: buildUprodIntro()),\n"
         "            if (isOutgoingOnly)\n              Positioned(\n                bottom: 6,\n"),
    ])
    # ⑥ 창 크기 조금 크게(12/30 강규진 주임 "지금보다 조금 더 크게") — 폭 280 → 320 · 높이는 내용 따라 자동(_updateWindowSize)
    edit("flutter/lib/desktop/pages/desktop_home_page.dart", [
        ("        width: isIncomingOnly ? 280.0 : 200.0,\n", "        width: isIncomingOnly ? 320.0 : 200.0,\n")])
    edit("flutter/lib/common.dart", [("var imcomingOnlyHomeSize = Size(280, 300);", "var imcomingOnlyHomeSize = Size(320, 340);")])
    # 시작 효과 그림(res/updesk/upro_intro.webp · 435×540 · 106장 · 약 6초 · 한 번 재생) → 앱 그림 폴더
    # 화면 코드가 '105번째(마지막) 장면'을 보고 닫으므로, 그림을 바꿔 장 수가 달라지면 여기서 빌드를 멈춘다
    _n = open("res/updesk/upro_intro.webp", "rb").read().count(b"ANMF")
    assert _n == 106, f"upro_intro.webp 장 수 {_n} != 106 — 화면 코드의 frame == 105 도 같이 고칠 것"
    shutil.copyfile("res/updesk/upro_intro.webp", "flutter/assets/upro_intro.webp"); print("asset upro_intro.webp")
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
