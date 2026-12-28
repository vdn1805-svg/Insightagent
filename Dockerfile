# One image with the web page and the backend.
#
#   docker build -t insightagent .
#   docker run --rm -p 127.0.0.1:8080:8080 --env-file backend/.env insightagent

# --- 1. Build the web page. Node.js is not needed in the final image. ---
FROM node:22-slim AS page
WORKDIR /page
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend ./
# An empty address: the page asks the same server that it came from.
RUN VITE_API_URL= npm run build

# --- 2. The backend, which also sends the page to the browser ---
FROM python:3.11-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
# XGBoost needs OpenMP.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Do not run as root, so a problem in the app cannot change the system.
RUN useradd --create-home app
WORKDIR /app
RUN mkdir data && chown app data

# These steps change rarely, so Docker can reuse them.
COPY backend/requirements.txt ./
# XGBoost brings a large library for graphics cards, which this app does not use.
RUN pip install -r requirements.txt && pip uninstall -y nvidia-nccl-cu12
USER app
RUN python -c "from chromadb.utils.embedding_functions import ONNXMiniLM_L6_V2 as M; M()(['hello'])" \
    && rm -f ~/.cache/chroma/onnx_models/*/onnx.tar.gz
ADD --chown=app https://github.com/lerocha/chinook-database/releases/download/v1.4.5/Chinook_Sqlite.sqlite data/chinook.sqlite

COPY backend/app app
COPY backend/samples samples
COPY --from=page /page/dist static

EXPOSE 8080
# Hosting services choose the port with PORT, and send HTTPS requests on as HTTP.
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers --forwarded-allow-ips '*'"]
