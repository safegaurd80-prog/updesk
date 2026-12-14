# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UPRO-D 보이는 이름 — 창 제목(작업표시줄·Alt+Tab)·알림 영역 글을 「UPRO-D(고객)」/「UPRO-D(기사)」로 · 안쪽 이름(APP_NAME·설정 폴더·서비스)은 그대로 둔다 | @KEY: runpy.run_path("res/updesk_name_patch.py", init_globals={"DISPLAY_NAME": ...})
# 2026-12-10 강규진 주임(김주하 대표님 회의) — 프로그램 이름 UPRO-D · 기사용 UPRO-D(기사) · 고객용 UPRO-D(고객).
# 왜 안쪽 이름은 그대로인가: 안쪽 이름(APP_NAME)을 바꾸면 설정 폴더·서비스·설치 이름이 새로 생겨
#   고객 PC 열쇠가 새로 만들어지고 기사 PC 에는 옛 프로그램과 새 프로그램이 따로 깔린다(괄호·한글은 서비스·파이프 이름에 위험).
# 원본 글이 바뀌면 assert 로 멈춘다(조용히 잘못 만들지 않음).
import pathlib

NAME = globals().get("DISPLAY_NAME", "")
assert NAME in ("UPRO-D(고객)", "UPRO-D(관리자)"), "DISPLAY_NAME 은 UPRO-D(고객) 또는 UPRO-D(관리자)"


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("name patched", path, len(pairs))


# ① 창 제목 — 모든 창(홈·원격·파일 전송…)이 이 한 곳에서 이름을 가져간다
edit("flutter/lib/common.dart", [
    ("String getWindowName({WindowType? overrideType}) {\n  final name = bind.mainGetAppNameSync();\n",
     "String getWindowName({WindowType? overrideType}) {\n  const name = '%s';\n" % NAME),
])
edit("flutter/lib/main.dart", [
    ("              : bind.mainGetAppNameSync(),\n", "              : '%s',\n" % NAME),
])
# ② 알림 영역(시계 옆) 마우스 올렸을 때 글
edit("src/tray.rs", [
    ('                "{} {}",\n                crate::get_app_name(),\n',
     '                "{} {}",\n                "%s",\n' % NAME),
])
# ③ 번역 글 속 프로그램 이름 — 원본은 'RustDesk' 를 안쪽 이름(UP-Desk / UP-Desk Pro)으로 바꿔 보여 준다
#    (예: 기사용 왼쪽 'UAC로 인해 … UP-Desk Pro 를 설치하세요' 칸 · 12/11 주임님 "실행판도 같이") → 보이는 이름으로
edit("src/lang.rs", [
    ("                let app_name = crate::get_app_name();\n                if !app_name.contains(\"RustDesk\") {\n",
     "                let app_name = \"%s\".to_owned();\n                if !app_name.contains(\"RustDesk\") {\n" % NAME),
])
print("UPRO-D name patch OK", NAME.encode("unicode_escape").decode("ascii"))  # 영문만 찍는다(윈도우 콘솔 cp1252 · 12/10)
