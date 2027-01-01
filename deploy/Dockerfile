FROM node:22-bookworm-slim AS web
WORKDIR /src/apps/web
COPY apps/web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/ ./
RUN npm run build
FROM python:3.12-slim-bookworm
WORKDIR /srv/academy
COPY apps/api/requirements-linux-py312.lock /tmp/requirements.lock
COPY apps/api/requirements-push-live-linux-py312.lock /tmp/requirements-push-live.lock
ARG ACADEMY_INSTALL_LIVE_PUSH=0
RUN python -m pip install --no-cache-dir --require-hashes -r /tmp/requirements.lock && \
    if [ "$ACADEMY_INSTALL_LIVE_PUSH" = "1" ]; then python -m pip install --no-cache-dir --require-hashes -r /tmp/requirements-push-live.lock; fi && \
    groupadd --gid 10001 academy && useradd --uid 10001 --gid 10001 --no-create-home academy && \
    mkdir -p /var/lib/academy/files && chown -R 10001:10001 /var/lib/academy
COPY apps/api/ apps/api/
COPY scripts/database.py scripts/database.py
COPY --from=web /src/apps/web/dist apps/web/dist
ENV PYTHONPATH=/srv/academy/apps/api PYTHONDONTWRITEBYTECODE=1
USER 10001:10001
EXPOSE 8080
CMD ["python","-m","uvicorn","app.main:create_app","--factory","--host","0.0.0.0","--port","8080","--workers","1"]
