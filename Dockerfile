# Stage 1: Build React frontend
FROM node:20-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI and a provisioned local embedding model
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    RETRIEVAL_MODEL_DIR=/app/models/bge-small-zh-v1.5 \
    RETRIEVAL_VECTORS=1 \
    RETRIEVAL_WARMUP=1 \
    HF_HUB_OFFLINE=1
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt
COPY backend/ /app/backend/
# Public weights are downloaded at build time, not during user requests.
RUN HF_HUB_OFFLINE=0 python /app/backend/scripts/provision_retrieval_model.py --output /app/models/bge-small-zh-v1.5
COPY --from=frontend-builder /build/frontend/dist /app/frontend/dist
RUN mkdir -p /app/backend/data
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]

