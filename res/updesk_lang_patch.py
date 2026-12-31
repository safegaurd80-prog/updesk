# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UPRO-D(고객) 언어는 한국어·영어 둘만 — 언어 목록에서 나머지 빼기 · 영어가 아니면 한국어로 보이기 | @KEY: updesk_patch.py 끝(ID만 연결 패치 다음)에서 실행 · 64·32비트 공통
# 2026-12-31 강규진 주임 "언어에서 한국어랑 영어만 남겨두고 나머지는 빼버리자" — 첫 화면 새 글은 한국어·영어 번역만 있어서
# 다른 언어를 고르면 아래 상태 줄만 바뀌고 위 글은 한국어로 남았다. 관리자용(updesk_pro_patch.py)은 이 파일을 부르지 않는다.
import pathlib


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("patched", path, len(pairs))


# ① 언어 목록(64비트 설정 화면·32비트 톱니바퀴 메뉴가 같이 쓰는 곳) — 한국어·영어만
edit("src/ui_interface.rs", [(
    "        .filter(|a| !hide_cjk || !crate::lang::is_cjk_lang(a.0))\n",
    "        .filter(|a| !hide_cjk || !crate::lang::is_cjk_lang(a.0))\n"
    "        .filter(|a| a.0 == \"ko\" || a.0 == \"en\") // UPRO-D(customer): ko/en only\n")])

# ② 보이는 말 — 영어가 아니면 한국어(예전에 고른 다른 언어가 남아 있거나 '기본'이 윈도우 언어를 따를 때도)
#    한글 글꼴이 없어 영어로 바꾸는 원래 장치(cjk_ui_unavailable → "en")는 그대로 둔다
edit("src/lang.rs", [(
    "        locale,\n        cjk_ui_unavailable(),\n    );\n",
    "        locale,\n        cjk_ui_unavailable(),\n    );\n"
    "    let lang = if lang == \"en\" { lang } else { \"ko\".to_owned() }; // UPRO-D(customer): ko/en only\n")])
print("UPRO-D lang patch OK")
