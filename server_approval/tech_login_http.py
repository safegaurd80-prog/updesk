# @LAYER: 컨트롤러 | @PORT: 21120(Cloudflare 문 updesk.uhdpro.net) | @ROLE: UP-Desk 기사용 로그인 입구 — /api/login·currentUser·logout(POST) · /api/login-options(GET, 빈 목록) 접수만 하고 판단은 TechAccounts 에 넘긴다 | @KEY: API_POST / api_post(accounts, path, body, headers, now)
"""2026-12-09 강규진 주임 — 기사용은 로그인해야 연결. 원본 RustDesk 프로그램이 부르는 주소 그대로 받는다.
공개 이유: 기사 PC 가 인터넷 너머에서 로그인해야 한다(Cloudflare 문 경로 목록에 이 4개만 더한다).
요청 본문·증표·비밀번호는 기록에 남기지 않는다(approval_api 가 경로·결과·IP 만 남김).
"""
from tech_account_service import bearer

API_GET = ("/api/login-options",)
API_POST = ("/api/login", "/api/currentUser", "/api/logout")
MAX_BODY = 4096       # 로그인 요청엔 기기 정보(os·이름)가 함께 온다
LOGIN_RATE = 30       # IP 하나당 1분에 로그인 시도 이 횟수까지(계정별 10번 잠금과 별도)


def api_get(path):
    return 200, []    # 구글 등 바깥 로그인 없음 — 원본 로그인 창이 빈 목록이면 아이디·비밀번호 칸만 보인다


def api_post(accounts, path, body, headers, now):
    if path == "/api/login":
        return accounts.login(body, now)
    token = bearer(headers)
    if path == "/api/currentUser":
        return accounts.current_user(token, now)
    return accounts.logout(token, now)
