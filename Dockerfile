# Meridian - production image. Build:  docker build -t meridian .
# Run:    docker run -p 8000:8000 -v meridian-data:/data \
#           -e MERIDIAN_SECRET=... -e MERIDIAN_ADMIN_EMAIL=you@example.org -e MERIDIAN_ADMIN_PASSWORD=... meridian
# Put an HTTPS reverse proxy (Caddy, nginx, or the hosting platform's) in front. See docs/DEPLOY.md.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MERIDIAN_ENV=production \
    MERIDIAN_DB=/data/meridian.db \
    PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend ./backend
COPY frontend ./frontend
COPY scripts ./scripts
COPY data/*.csv ./data/

RUN useradd --create-home --uid 10001 meridian && mkdir -p /data && chown meridian /data
USER meridian
VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=60s \
  CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:%s/api/health' % os.getenv('PORT', '8000'), timeout=4)"

CMD ["python", "-m", "backend.server"]
