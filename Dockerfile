# Kinbudget for amd64 and arm64. Build stages run natively on the build machine and the last stage
# has no RUN, so no emulation is needed:
#   docker buildx build --platform linux/amd64,linux/arm64 .
FROM --platform=$BUILDPLATFORM node:22-bookworm-slim AS web
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-fund --no-audit
COPY apps/web ./
RUN npm run build

FROM --platform=$BUILDPLATFORM ghcr.io/astral-sh/uv:python3.12-bookworm-slim AS deps
# Set by buildx to the platform being built. Wheels are fetched for it, not for the build machine.
ARG TARGETARCH
WORKDIR /build
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN case "$TARGETARCH" in \
      amd64) arch=x86_64 ;; \
      arm64) arch=aarch64 ;; \
      *) echo "Unsupported platform: $TARGETARCH" >&2; exit 1 ;; \
    esac \
 && uv export --frozen --no-dev --no-emit-project -o requirements.txt \
 && uv pip install --target /deps --python-platform "$arch-manylinux_2_36" \
      --python-version 3.12 --only-binary=:all: -r requirements.txt \
 && mkdir /data

FROM python:3.12-slim-bookworm
WORKDIR /app
COPY --from=deps /deps /deps
# An empty data folder owned by the app's user. A Docker volume mounted here starts with this
# owner, so uploads can be written. A Kubernetes volume brings its own permissions instead.
COPY --from=deps --chown=1004:102 /data /data
COPY apps/api/alembic.ini ./
COPY apps/api/migrations ./migrations
COPY apps/api/src ./src
COPY --from=web /web/dist ./web
ENV PYTHONPATH=/deps:/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    KINBUDGET_WEB_DIR=/app/web KINBUDGET_DATA_DIR=/data
USER 1004:102
EXPOSE 8010
CMD ["python", "-m", "uvicorn", "kinbudget_api.main:app", "--host", "0.0.0.0", "--port", "8010", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]
