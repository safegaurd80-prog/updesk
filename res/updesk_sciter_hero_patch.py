# @LAYER: 도구 | @PORT: 없음(빌드 러너) | @ROLE: UPRO-D(고객) 32비트(옛날 화면 Sciter) 첫 화면을 64비트 test-8 과 같게 — 가운데 큰 연결 ID · 빨간 짧은 줄 · 1·2·3 안내 · 회색 고객센터 줄 · 아래 상태 줄 오른쪽 톱니바퀴 · 창 폭 320 (시작 효과는 뺌) | @KEY: updesk_sciter_patch.py 끝(ID만 연결 패치 다음)에서 실행
# 2026-12-30 강규진 주임 "32비트도 시작효과만 빼고 64비트 프로그램처럼". 원본 글이 바뀌면 assert 로 멈춘다.
import pathlib


def edit(path, pairs):
    p = pathlib.Path(path); s = p.read_text(encoding="utf-8")
    for old, new in pairs:
        c = s.count(old)
        assert c == 1, f"{path}: 기대 문자열이 {c}회 발견됨(원본이 바뀐 듯) → {old[:60]!r}"
        s = s.replace(old, new)
    p.write_text(s, encoding="utf-8"); print("patched", path, len(pairs))


def u(t):  # 한글은 \uXXXX 로(옛날 화면 도구가 한글 바이트를 윈도우 기본 글자표로 읽어 깨짐 · 11/25)
    return '{"' + "".join(c if ord(c) < 128 else "\\u%04X" % ord(c) for c in t) + '"}'


# 64비트(updesk_idonly_patch.py)와 같은 글
LABEL = "연결 ID"
STEPS = ("위 번호를 상담 기사에게 불러 주세요", "기사가 연결하면 화면이 공유됩니다", "끝나면 이 창을 닫으면 됩니다")
GEAR = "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"  # 회색 톱니바퀴 36×36 PNG(18px 로 보임 · 라이트·다크 둘 다 보이는 회색)

HERO = ('{incoming_only ? <div .uprod-hero><div .k>' + u(LABEL) + '</div>'
        '{key_confirmed ? <input type="text" readonly value={formatId(get_id())}/> : <div .k>{translate("Generating ...")}</div>}'
        '<div .redline /><div .steps>'
        + "".join(f'<div><span .sn>{i}</span>{u(t)}</div>' for i, t in enumerate(STEPS, 1)) +
        '</div><div .help><span .t>' + u("UHDPRO 고객센터") + '</span><b>1666-4331</b></div></div> : ""}')

edit("src/ui/index.tis", [
    ("const incoming_only_width = 300;", "const incoming_only_width = 320;"),
    ("disable_installation) ? 560 : 560));", "disable_installation) ? 440 : 440));"),
    ("scaleIt(incoming_only ? 560 : 600));", "scaleIt(incoming_only ? 440 : 600));"),
    # 새 첫 화면 — 옛 ID 상자·고객센터 칸 자리 바로 앞(옛 것은 아래 CSS 로 숨김 · ID 상자 안 메뉴는 살려 둠)
    ("{false && <PasswordArea />}", "{false && <PasswordArea />}\n                        " + HERO),
    # 톱니바퀴 = 아래 상태 줄 오른쪽 · 누르면 옛 '⋮' 메뉴와 같은 메뉴(showSettings 가 #open-settings 를 기준점으로 씀)
    ("                {service_stopped ? <span .link #start-service>{translate('Start service')}</span> : \"\"}\n",
     "                {service_stopped ? <span .link #start-service>{translate('Start service')}</span> : \"\"}\n"
     "                {incoming_only ? <span .link #open-settings /> : \"\"}\n"),
])

# 톱니바퀴 메뉴 항목 누름 처리(12/31 주임님 "메뉴는 열리는데 클릭해도 동작이 안 돼") — 옛 화면 도구는 메뉴 누름 신호를
# 메뉴를 연 단추(#open-settings) 쪽으로 보내서 원래 처리하던 ID 상자 안 메뉴(MyIdMenu)까지 안 간다.
# 원본도 같은 까닭으로 outgoing_only 용 전역 처리를 따로 둔다(index.tis 'Event handlers for outgoing_only mode') — 같은 방식 · 고객 메뉴에 보이는 항목만.
pathlib.Path("src/ui/index.tis").write_text(pathlib.Path("src/ui/index.tis").read_text(encoding="utf-8") + '''
// UPRO-D(customer) 32-bit: gear menu (popup opened from #open-settings) - clicks do not reach MyIdMenu, handle them here
event click $(menu#config-options>li) (_, me) {
    if (!incoming_only || me.state.disabled) return;
    if (me.id == "allow-darktheme") {
        handler.set_option(me.id, handler.get_option(me.id) == "Y" ? default_option_no : "Y");
        updateTheme();
    } else if (me.id == "stop-service") {
        handler.set_option("stop-service", service_stopped ? default_option_no : "Y");
    } else if (me.id == "about") {
        showAbout();
    }
}
event click $(menu#languages>li) (_, me) {
    if (!incoming_only || me.state.disabled) return;
    var v = me.id;
    if (v == "default") v = default_option_lang;
    handler.set_local_option("lang", v);
    app.update();
}
''', encoding="utf-8")

CSS = '''
/* UPRO-D(고객) 32-bit first screen = 64-bit test-8 (12/30) */
.left-pane > div:nth-child(1) { padding: 22px 18px 60px; }
.left-pane .title, .left-pane div.lighter-text, div.updesk-support { display: none; }
/* old ID box: off screen, not display:none, so its menu (MyIdMenu) still works - same trick as outgoing_only */
div.updesk-id { position: absolute; left: -10000px; top: -10000px; width: 0; height: 0; overflow: hidden; }
div.uprod-hero { text-align: center; }
div.uprod-hero .k { font-size: 14px; color: color(light-text); }
div.uprod-hero input[type=text] { width: *; text-align: center; font-size: 40px; font-weight: 900; height: 1.25em; padding: 0; border: none; background: transparent; color: color(text); }
div.uprod-hero .redline { width: 50px; height: 4px; background: #CC0000; border-radius: 2px; margin: 8px * 18px; }
div.uprod-hero .steps { text-align: left; font-size: 14px; }
div.uprod-hero .steps > div { white-space: nowrap; margin-bottom: 8px; line-height: 22px; }
div.uprod-hero span.sn { display: inline-block; width: 22px; height: 22px; line-height: 22px; border-radius: 11px; background: #111111; color: white; font-size: 12px; font-weight: bold; text-align: center; margin-right: 8px; }
html.darktheme div.uprod-hero span.sn { background: #CC0000; }
div.uprod-hero .help { flow: horizontal; vertical-align: middle; text-align: left; background: #F4F5F7; border-radius: 9px; padding: 9px 12px; margin-top: 16px; font-size: 12px; color: color(light-text); }
html.darktheme div.uprod-hero .help { background: #232428; }
div.uprod-hero .help span.t { width: *; }
div.uprod-hero .help b { color: #CC0000; font-size: 16px; font-weight: 900; }
div.connect-status span#open-settings { position: absolute; right: 12px; top: 0.75em; width: 18px; height: 18px; margin: 0; background: url('data:image/png;base64,__GEAR__') no-repeat; background-size: 18px 18px; }
'''.replace("__GEAR__", GEAR)
p = pathlib.Path("src/ui/index.css"); p.write_text(p.read_text(encoding="utf-8") + CSS, encoding="utf-8")
print("UPRO-D 32-bit hero patch OK")
