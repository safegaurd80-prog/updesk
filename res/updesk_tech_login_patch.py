# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UP-Desk Pro(기사용) 기사 계정 로그인 패치 — updesk_tech_login.dart 를 넣고 세 자리에 연결: 켤 때(main 창) 로그인 시작 · 연결 단추 앞 로그인 확인 · 마지막 창 닫을 때 로그아웃 | @KEY: updesk_pro_patch.py ⑧ 에서 runpy 로 실행
# 2026-12-09 강규진 주임(대표님 피드백) — 12/04 「내 PC 표」(updesk_tech_ticket) 대신. 고객용(updesk_patch.py)에는 넣지 않는다.
# 원본 글이 바뀌면 assert 로 멈춘다(조용히 잘못 만들지 않음).
import pathlib, shutil


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("tech login patched", path, len(pairs))


shutil.copyfile("res/updesk_tech_login.dart", "flutter/lib/updesk_tech_login.dart")

# ① 켤 때 — 지난 로그인 지우고 로그인 창(데스크톱 main 창 시작에서만)
edit("flutter/lib/main.dart", [
    ("import 'common.dart';\n", "import 'common.dart';\nimport 'updesk_tech_login.dart';\n"),
    ("  await Future.wait([gFFI.abModel.loadCache(), gFFI.groupModel.loadCache()]);\n"
     "  gFFI.userModel.refreshCurrentUser();\n"
     "  runApp(App());\n"
     "\n"
     "  bool? alwaysOnTop;",
     "  await Future.wait([gFFI.abModel.loadCache(), gFFI.groupModel.loadCache()]);\n"
     "  await updeskTechLoginStart();\n"
     "  gFFI.userModel.refreshCurrentUser();\n"
     "  runApp(App());\n"
     "\n"
     "  bool? alwaysOnTop;"),
])

# ② 연결 단추 — 로그인 안 했으면 로그인 창부터 · ③ 마지막 창 닫을 때 로그아웃
edit("flutter/lib/common.dart", [
    ("import 'dart:async';\n", "import 'dart:async';\nimport 'package:flutter_hbb/updesk_tech_login.dart';\n"),
    ("    bool? isSharedPassword}) async {\n  if (id == '') return;\n",
     "    bool? isSharedPassword}) async {\n  if (id == '') return;\n  if (!await updeskTechEnsureLogin()) return;\n"),
    ('      debugPrint("Start closing RustDesk...");\n',
     '      await updeskTechLogoutOnExit();\n      debugPrint("Start closing RustDesk...");\n'),
])
print("UP-Desk Pro tech login patch OK")
