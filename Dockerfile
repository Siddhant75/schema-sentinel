# Build the browser bundle independently so runtime image contains no Node toolchain.
FROM node:22.14.0-bookworm-slim AS frontend-builder
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.11-slim AS application
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SAFETY_CASE_DIR=/data/safety-cases
COPY pyproject.toml ./
COPY schema_sentinel/ ./schema_sentinel/
RUN pip install --no-cache-dir .
RUN mkdir -p /data/safety-cases
COPY --from=frontend-builder /web/dist ./web/dist
EXPOSE 8000
CMD ["uvicorn", "schema_sentinel.api:app", "--host", "0.0.0.0", "--port", "8000"]
