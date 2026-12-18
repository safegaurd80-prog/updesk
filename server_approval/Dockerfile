# @LAYER: INFRA | @PORT: 21120 | @ROLE: UP-Desk 새 PC 승인 창구 그림(이미지) · 기사 계정 로그인(12/09) — 표준 파이썬 + cryptography 하나 | @KEY: docker compose build updesk_approval
FROM python:3.12.8-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt /app/
RUN pip install --no-cache-dir -r requirements.txt
COPY approval_repo.py approval_service.py approval_api.py approval_admin.py approval_admin_http.py \
     tech_account_repo.py tech_account_service.py tech_login_http.py tech_seat_repo.py tech_seat_service.py nexus_verify_client.py /app/
EXPOSE 21120 21121
CMD ["python", "approval_api.py"]
