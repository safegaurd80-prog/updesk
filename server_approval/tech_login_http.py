# @LAYER: 컨트롤러 | @PORT: 21120(Cloudflare 문 updesk.uhdpro.net) | @ROLE: UPRO-D(기사) 입구 — /api/login·currentUser·logout(POST) · /api/login-options(GET, 빈 목록) · 원격 자리 /api/updesk/seat/*(POST) 접수만 하고 판단은 TechAccounts·TechSeats 에 넘긴다 | @KEY: API_POST / api_post(accounts, seats, path, body, headers, now)
"""2026-12-09·12-10 강규진 주임 — 기사용은 NEXUS 아이디로 로그인해야 연결 · 원격 자리·대기열(결정 = docs/HANDOVER/결정_UPRO-D_다시구현_20261210.md).
원본 RustDesk 프로그램이 부르는 로그인 주소 그대로 + 우리 기사용이 부르는 자리 주소.
공개 이유: 기사 PC 가 인터넷 너머에서 로그인·자리 요청을 해야 한다(Cloudflare 문 경로 목록에 /api/ 만 더한다).
요청 본문·증표·비밀번호는 기록에 남기지 않는다(approval_api 가 경로·결과·IP 만 남김).
"""
from tech_account_service import bearer

SEAT_PREFIX = "/api/updesk/seat/"
SEAT_ACTIONS = ("acquire", "state", "accept", "leave", "renew", "release")
API_GET = ("/api/login-options",)
API_POST = ("/api/login", "/api/currentUser", "/api/logout") + tuple(SEAT_PREFIX + a for a in SEAT_ACTIONS)
MAX_BODY = 4096       # 로그인 요청엔 기기 정보(os·이름)가 함께 온다
LOGIN_RATE = 30       # IP 하나당 1분에 로그인 시도 이 횟수까지(아이디별 10번 잠금과 별도)
SEAT_RATE = 600       # IP 하나당 1분에 자리 요청 이 횟수까지(대기 5초마다 = 1명 12번 · 한 사무실 여러 기사)


def api_get(path):
    return 200, []    # 구글 등 바깥 로그인 없음 — 원본 로그인 창이 빈 목록이면 아이디·비밀번호 칸만 보인다


def api_post(accounts, seats, path, body, headers, now):
    if path == "/api/login":
        return accounts.login(body, now)
    token = bearer(headers)
    if path == "/api/currentUser":
        return accounts.current_user(token, now)
    if path == "/api/logout":
        seats.forget(token, now)
        return accounts.logout(token, now)
    return seats.handle(path[len(SEAT_PREFIX):], token, now)
