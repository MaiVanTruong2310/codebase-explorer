# Backend FastAPI. Build với context là thư mục `backend/` (Railway: Root Directory = backend).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Cài thư viện trước để tận dụng cache của lớp Docker.
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY migrations ./migrations
COPY src ./src

# Chạy bằng người dùng thường, không dùng root.
RUN useradd --create-home --uid 10001 app && chown -R app:app /app
USER app

# Railway cấp cổng qua biến PORT. Migration chạy trước khi nhận request (idempotent);
# nếu migration lỗi thì container dừng, không phục vụ trên schema cũ.
CMD ["sh", "-c", "python -m alembic upgrade head && exec python -m uvicorn explorer.api.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
