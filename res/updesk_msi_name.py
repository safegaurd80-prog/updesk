# @LAYER: 도구 | @PORT: 없음(빌드 러너 · updesk-pro.yml 의 Build msi) | @ROLE: UPRO-D(기사) 설치판(.msi) 이름 — 안쪽 이름은 프로그램과 같은 "UP-Desk Pro"(설치됨 인식·서비스 이름 일치) · 바탕화면/시작 메뉴 아이콘 이름만 "UPRO-D(기사)"(한국어 글자표 949) | @KEY: python updesk_msi_name.py pre <preprocess.py> / post <Package.en-us.wxl>
"""ASCII-only prints (Windows runner console is cp1252)."""
import sys
from pathlib import Path

APP = "UP-Desk Pro"          # 프로그램 안쪽 이름(updesk_pro_patch.py 의 APP_NAME) — 설치 폴더·서비스·설정 파일 이름
SHOWN = "UPRO-D(관리자)"        # 사용자가 보는 이름 — 아이콘·제어판 목록·설치 창 제목
SHORTCUTS = {                 # 트레이 시작 아이콘 이름은 그대로(설치판이 그 이름으로 지운다)
    "SC_Client": SHOWN,
    "SC_Client_Desc": SHOWN + " 시작",
    "SC_Uninstall": SHOWN + " 제거",
    "SC_Uninstall_Desc": SHOWN + " 을(를) 이 컴퓨터에서 제거합니다",
}


def pre(path):
    """preprocess.py 가 앱을 셸로 부를 때 경로를 따옴표로 감싼다(이름에 빈칸)."""
    p = Path(path)
    t = p.read_text(encoding="utf-8")
    old = 'f"{dist_app} {args}"'
    if old not in t:
        raise SystemExit("pre: launch line not found in " + path)
    p.write_text(t.replace(old, "f'\"{dist_app}\" {args}'", 1), encoding="utf-8")
    print("msi name pre OK")


def post(path):
    """preprocess 가 RustDesk -> UP-Desk Pro 로 바꾼 뒤: 글자표 949 + 아이콘 이름만 UPRO-D(관리자)."""
    p = Path(path)
    t = p.read_text(encoding="utf-8-sig")
    for old, new in (('Codepage="1252"', 'Codepage="949"'),
                     ('<String Id="SummaryCodepage" Value="1252" />', '<String Id="SummaryCodepage" Value="949" />')):
        if t.count(old) != 1:
            raise SystemExit("post: expected one " + old.split("=")[0])
        t = t.replace(old, new)
    for sid, val in SHORTCUTS.items():
        head = '<String Id="%s" Value="' % sid
        i = t.find(head)
        if i < 0 or t.find(head, i + 1) >= 0:
            raise SystemExit("post: string id not found exactly once: " + sid)
        j = t.index('"', i + len(head))
        if APP not in t[i + len(head):j]:
            raise SystemExit("post: app name missing in " + sid + " (preprocess --app-name not applied?)")
        t = t[:i + len(head)] + val + t[j:]
    p.write_text(t, encoding="utf-8-sig")
    # 설치판 표(데이터베이스) 글자표도 949 로 — wxl 만 바꾸면 WiX 가 표를 1252 로 만들어 한글에서 멈춘다(12/11 WIX0311)
    w = p.parents[1] / "Package.wxs"
    s = w.read_text(encoding="utf-8-sig")
    head = '<Package Name="$(var.Product)" '
    if s.count(head) != 1 or "Codepage=" in s[s.index(head):s.index(">", s.index(head))]:
        raise SystemExit("post: Package element not found once or already has Codepage")
    # 제어판 목록·설치 창 제목 = 보이는 이름(12/15 강규진 주임) — 설치 폴더·서비스·설정 파일은 $(var.Product) 그대로라 원격 번호 안 바뀜
    w.write_text(s.replace(head, '<Package Name="%s" Codepage="949" ' % SHOWN, 1), encoding="utf-8-sig")
    # 원격 프린터는 [ProductName] 으로 이름을 짓는데 프로그램은 안쪽 이름으로 찾는다 → 안쪽 이름으로 고정
    c = p.parents[1] / "Components" / "RustDesk.wxs"
    r = c.read_text(encoding="utf-8-sig")
    for old, new in (('Value="[ProductName]|[INSTALLFOLDER_INNER]"', 'Value="$(var.Product)|[INSTALLFOLDER_INNER]"'),
                     ('Property="UninstallPrinter" Value="[ProductName]"', 'Property="UninstallPrinter" Value="$(var.Product)"')):
        if r.count(old) != 1:
            raise SystemExit("post: printer param not found once: " + old)
        r = r.replace(old, new)
    if "[ProductName]" in r:
        raise SystemExit("post: [ProductName] still used in RustDesk.wxs")
    c.write_text(r, encoding="utf-8-sig")
    print("msi name post OK")


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("pre", "post"):
        raise SystemExit("usage: updesk_msi_name.py pre <preprocess.py> | post <Package.en-us.wxl>")
    (pre if sys.argv[1] == "pre" else post)(sys.argv[2])
