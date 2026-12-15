# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UPRO-D(관리자·고객 64비트) 글씨체 패치 — 나눔고딕(굵게 = 보통 글씨 · 아주 굵게 = 제목) 동봉 · 화면 전체 글씨체 · 제목(제목 글씨·설정 머리·설정 칸 제목·대화창 제목) 아주 굵게 | @KEY: updesk_pro_patch.py·updesk_patch.py 에서 runpy 로 실행
# 2026-12-15 강규진 주임(관리자용 → 같은 날 "고객용도 관리자용처럼"): "나눔고딕 … 제목 같은 부류들은 아주 굵게, 나머지 글씨들은 굵게" (예상 그림 docs/preview/UPRO-D_관리자_나눔고딕_예상_20261215.png)
# 글씨 파일 = 나눔고딕 Bold·ExtraBold 두 개만(무료 사용 허락 OFL — res/updesk/fonts/OFL.txt 같이 넣음).
# 보통(400) 글씨는 가장 가까운 Bold(700) 로, 제목(800)은 ExtraBold 로 그려진다(파일 안의 굵기 정보로 고름).
# 원본 글이 바뀌면 assert 로 멈춘다(조용히 잘못 만들지 않음).
import pathlib
import shutil

FAMILY = "UpdeskNanum"


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("font patched", path, len(pairs))


# ① 글씨 파일 넣기
dst = pathlib.Path("flutter/assets/fonts"); dst.mkdir(parents=True, exist_ok=True)
for name in ("NanumGothic-Bold.ttf", "NanumGothic-ExtraBold.ttf", "OFL.txt"):
    src = pathlib.Path("res/updesk/fonts") / name
    assert src.is_file() and src.stat().st_size > 1000, f"글씨 파일 없음: {src}"
    shutil.copyfile(src, dst / name); print("font", src, "->", dst / name)

edit("flutter/pubspec.yaml", [
    ("  fonts:\n    - family: GestureIcons\n",
     f"  fonts:\n    - family: {FAMILY}\n      fonts:\n"
     "        - asset: assets/fonts/NanumGothic-Bold.ttf\n          weight: 700\n"
     "        - asset: assets/fonts/NanumGothic-ExtraBold.ttf\n          weight: 800\n"
     "    - family: GestureIcons\n"),
])

# ② 화면 전체 글씨체(밝은·어두운 화면) + 제목 글씨(titleLarge = 내 데스크탑·원격 데스크탑 제어·대화창 제목) 아주 굵게
edit("flutter/lib/common.dart", [
    ("    useMaterial3: false,\n    brightness: Brightness.light,\n",
     f"    useMaterial3: false,\n    brightness: Brightness.light,\n    fontFamily: '{FAMILY}',\n"),
    ("    useMaterial3: false,\n    brightness: Brightness.dark,\n",
     f"    useMaterial3: false,\n    brightness: Brightness.dark,\n    fontFamily: '{FAMILY}',\n"),
    ("titleLarge: TextStyle(fontSize: 19, color: Colors.black87),",
     "titleLarge: TextStyle(fontSize: 19, color: Colors.black87, fontWeight: FontWeight.w800),"),
    ("titleLarge: TextStyle(fontSize: 19),",
     "titleLarge: TextStyle(fontSize: 19, fontWeight: FontWeight.w800),"),
])

# ③ 설정 화면 — 왼쪽 위 「설정」 머리 · 각 칸 제목(언어·테마·○○ 정보 …) 아주 굵게
edit("flutter/lib/desktop/pages/desktop_setting_page.dart", [
    ("        fontSize: _kTitleFontSize,\n        fontWeight: FontWeight.w400,\n",
     "        fontSize: _kTitleFontSize,\n        fontWeight: FontWeight.w800,\n"),
    ("                      style: const TextStyle(\n                        fontSize: _kTitleFontSize,\n                      ),\n",
     "                      style: const TextStyle(\n                        fontSize: _kTitleFontSize,\n                        fontWeight: FontWeight.w800,\n                      ),\n"),
])

# ④ 원격 번호 칸 — 원본이 부르는 WorkSans 는 동봉돼 있지 않아 윈도우 기본 글씨로 나왔다 → 나눔고딕
for f in ("flutter/lib/desktop/pages/connection_page.dart", "flutter/lib/common/widgets/overlay.dart"):
    edit(f, [("fontFamily: 'WorkSans'", f"fontFamily: '{FAMILY}'")])

print("UPRO-D font patch OK")
