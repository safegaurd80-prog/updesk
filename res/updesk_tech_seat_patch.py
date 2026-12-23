# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UPRO-D(기사) 원격 자리 패치 — updesk_tech_seat.dart 를 넣고 잇는다: [연결] 앞 자리 빌리기·대기 창 · 원격 창 시작 때 계속 이어가기 묻기 · 원격 창 닫을 때 자리 반납 · 로그인 창 글자 "NEXUS 아이디/비밀번호" | @KEY: updesk_pro_patch.py ⑨ 에서 runpy 로 실행(updesk_tech_login_patch.py 다음)
# 2026-12-10 강규진 주임(김주하 대표님 회의) — 결정 = docs/HANDOVER/결정_UPRO-D_다시구현_20261210.md (UHDPRO-AI-SERVER). 고객용에는 넣지 않는다.
# 원본 글이 바뀌면 assert 로 멈춘다(조용히 잘못 만들지 않음).
import pathlib, shutil


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("tech seat patched", path, len(pairs))


shutil.copyfile("res/updesk_tech_seat.dart", "flutter/lib/updesk_tech_seat.dart")

# ① [연결] — 로그인 확인 다음에 자리 빌리기(원격 화면만 새 자리 · 파일 전송 등은 이미 받은 자리로)
edit("flutter/lib/common.dart", [
    ("import 'package:flutter_hbb/updesk_tech_login.dart';\n",
     "import 'package:flutter_hbb/updesk_tech_login.dart';\nimport 'package:flutter_hbb/updesk_tech_seat.dart';\n"),
    ("  if (!await updeskTechEnsureLogin()) return;\n",
     "  if (!await updeskTechEnsureLogin()) return;\n"
     "  if (!await updeskTechSeat(\n"
     "      isRemote: !isFileTransfer && !isViewCamera && !isTerminal && !isTcpTunneling && !isRDP)) return;\n"),
])

# ② 원격 창 — 시작 때 계속 이어가기 묻기(관리자는 안 물음) · 닫을 때(다른 창으로 옮기는 경우 빼고) 자리 반납
edit("flutter/lib/desktop/pages/remote_page.dart", [
    ("import 'dart:async';\n", "import 'dart:async';\nimport 'package:flutter_hbb/updesk_tech_seat.dart';\n"),
    ("  late FFI _ffi;\n", "  late FFI _ffi;\n  UpdeskTechKeepAlive? _updeskKeep;\n"),
    ("    Get.put<FFI>(_ffi, tag: widget.id);\n",
     "    Get.put<FFI>(_ffi, tag: widget.id);\n"
     "    _updeskKeep = UpdeskTechKeepAlive(_ffi.dialogManager, widget.id,\n"
     "        () => _ffi.ffiModel.waitForFirstImage.isTrue)..start();\n"),
    ("    final closeSession = closeSessionOnDispose.remove(widget.id) ?? true;\n",
     "    final closeSession = closeSessionOnDispose.remove(widget.id) ?? true;\n"
     "    _updeskKeep?.stop();\n"
     "    if (closeSession) unawaited(updeskTechSeatRelease());\n"),
])

# ③ 로그인 창 글자 — 각자의 NEXUS 아이디·비밀번호(12/10)
edit("flutter/lib/common/widgets/login.dart", [
    ("                title: translate(DialogTextField.kUsernameTitle),\n                controller: username,\n",
     "                title: 'NEXUS 아이디',\n                controller: username,\n"),
    ("            PasswordWidget(\n              controller: pass,\n              autoFocus: false,\n",
     "            PasswordWidget(\n              title: 'NEXUS 비밀번호',\n              controller: pass,\n              autoFocus: false,\n"),
])
print("UPRO-D tech seat patch OK")
