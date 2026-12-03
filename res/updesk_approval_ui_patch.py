# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UP-Desk 고객용 화면 — 새 PC 승인 안내 칸(updesk_approval_banner.dart)을 홈 화면 ID 위에 끼운다 · 칸이 생기거나 사라지면 창 높이를 다시 맞춘다 | @KEY: updesk_patch.py 끝에서 runpy
# 2026-12-02 강규진 주임 "분담표대로 진행하고 64비트 먼저". 32비트(Sciter 화면)는 다음 차례 — 이 패치는 Flutter 화면만 고친다.
import pathlib, shutil

def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("approval ui patched", path, len(pairs))

# ① 안내 칸 파일
dst = "flutter/lib/desktop/widgets/updesk_approval_banner.dart"
shutil.copyfile("res/updesk_approval_banner.dart", dst); print("approval banner ->", dst)

# ② 홈 화면 — ID 칸 바로 위(받기 전용 고객 화면에서만)
edit("flutter/lib/desktop/pages/desktop_home_page.dart", [
    ("import 'package:flutter_hbb/desktop/widgets/update_progress.dart';\n",
     "import 'package:flutter_hbb/desktop/widgets/update_progress.dart';\n"
     "import 'package:flutter_hbb/desktop/widgets/updesk_approval_banner.dart';\n"),
    ("      buildTip(context),\n",
     "      buildTip(context),\n"
     "      if (isIncomingOnly)\n"
     "        UpdeskApprovalBanner(onLayoutChanged: () {\n"
     "          if (isInHomePage()) {\n"
     "            Future.delayed(Duration(milliseconds: 300), () {\n"
     "              _updateWindowSize();\n"
     "            });\n"
     "          }\n"
     "        }),\n"),
])
print("UP-Desk approval ui patch OK")
