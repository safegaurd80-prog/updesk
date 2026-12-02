# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UP-Desk Pro(기사용) 화면 — 새 PC 승인 탭(updesk_approval_tab.dart)을 홈 화면 목록 아이콘 줄 끝에 붙이고, 열리면 PC 목록 자리에 승인 목록을 보인다 | @KEY: updesk_pro_patch.py 끝에서 runpy
# 2026-12-02 강규진 주임 "분담표대로 진행" · C안. 원래 목록 탭 번호(최근·즐겨찾기 등)는 건드리지 않는다(저장된 탭 번호가 꼬이지 않게 별도 단추로 붙임).
import pathlib, shutil

def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("pro approval patched", path, len(pairs))

for name in ("updesk_approval_button.dart", "updesk_approval_tab.dart"):
    dst = "flutter/lib/common/widgets/" + name
    shutil.copyfile("res/" + name, dst); print("approval tab ->", dst)

edit("flutter/lib/common/widgets/peer_tab_page.dart", [
    ("import 'package:flutter_hbb/common/widgets/peer_card.dart';\n",
     "import 'package:flutter_hbb/common/widgets/peer_card.dart';\n"
     "import 'package:flutter_hbb/common/widgets/updesk_approval_button.dart';\n"
     "import 'package:flutter_hbb/common/widgets/updesk_approval_tab.dart';\n"),
    # 아이콘 줄 끝(검색·보기 단추 앞)에 "✔ 승인"
    ("                            _createSwitchBar(context))),\n",
     "                            _createSwitchBar(context))),\n"
     "                    const UpdeskApprovalTabButton(),\n"),
    # 승인이 열려 있으면 PC 목록 자리에 승인 목록
    ("        _createPeersView(),\n",
     "        ValueListenableBuilder<bool>(\n"
     "          valueListenable: updeskApprovalOpen,\n"
     "          builder: (context, open, _) => open\n"
     "              ? const Expanded(\n"
     "                  child: Padding(\n"
     "                      padding: EdgeInsets.symmetric(vertical: 12.0),\n"
     "                      child: UpdeskApprovalPane()))\n"
     "              : _createPeersView(),\n"
     "        ),\n"),
    # 다른 목록 아이콘을 누르면 승인 목록을 닫는다
    ("                              await handleTabSelection(t);\n",
     "                              updeskApprovalOpen.value = false;\n"
     "                              await handleTabSelection(t);\n"),
])
print("UP-Desk Pro approval patch OK")
