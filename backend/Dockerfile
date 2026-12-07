# Backend FastAPI, image dùng chung cho API và worker. Build với context là thư mục `backend/`
# (Railway: Root Directory = backend; sau này ECS Fargate):
#   docker build -t codebase-explorer-backend backend
# Không chứa bí mật: DATABASE_URL, BASIC_AUTH_PASSWORD... truyền qua biến môi trường
# (biến của Railway service, hoặc Secrets Manager khi chạy trên ECS).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Trên cloud không quét thư mục cục bộ; repo đến từ GitHub.
    LOCAL_SCAN_ENABLED=false \
    # Edge Railway ghi đè X-Real-IP bằng IP nó thấy và dùng HTTPS (api/client_ip.py). Triển
    # khai sau proxy khác thì đổi theo proxy đó; không bao giờ tin X-Forwarded-For.
    CLIENT_IP_HEADER=x-real-ip \
    TRUST_FORWARDED_PROTO=true

WORKDIR /app

# Cài thư viện trước để tận dụng cache của lớp Docker.
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src

# Chạy bằng người dùng thường, không dùng root. Thư mục tạm khi quét nằm trong /tmp.
RUN useradd --create-home --uid 10001 app && chown -R app:app /app
USER app

EXPOSE 8000

# Railway cấp cổng qua biến PORT. Migration chạy trước khi nhận request (idempotent);
# nếu migration lỗi thì container dừng, không phục vụ trên schema cũ. Không dùng
# --proxy-headers của uvicorn: với --forwarded-allow-ips='*' nó lấy IP do client tự ghi trong
# X-Forwarded-For. IP và scheme do ClientIpMiddleware xử lý theo biến môi trường ở trên.
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn explorer.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers"]
