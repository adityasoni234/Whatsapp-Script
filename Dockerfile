# Cloud / always-on server image. Chromium runs headed on a virtual display (Xvfb); the WhatsApp QR is shown in the
# web UI, so no remote desktop is needed.
FROM node:20-slim AS ui
WORKDIR /ui
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 WA_HOST=0.0.0.0 WA_NO_SANDBOX=1 WA_DATA_DIR=/data
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends xvfb xauth libatomic1 && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && python -m playwright install --with-deps chromium
COPY backend/ backend/
COPY docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
COPY --from=ui /ui/dist frontend/dist
VOLUME /data
EXPOSE 8000
WORKDIR /app/backend
CMD ["docker-entrypoint.sh"]
