FROM node:24-bookworm-slim AS web
WORKDIR /web
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ .
RUN npm run build

FROM python:3.12-slim-bookworm AS server
ARG TARGETARCH
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 curl ca-certificates && rm -rf /var/lib/apt/lists/*
WORKDIR /app
RUN arch=$([ "$TARGETARCH" = arm64 ] && echo arm64 || echo x86_64) && \
    base=https://github.com/k8sgpt-ai/k8sgpt/releases/download/v0.4.41 && file=k8sgpt_Linux_$arch.tar.gz && \
    curl -fsSLO "$base/$file" && curl -fsSL "$base/checksums.txt" | grep " $file$" | sha256sum -c - && \
    tar -xzf "$file" -C /usr/local/bin k8sgpt && tar -xzf "$file" LICENSE && rm "$file"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY sentinel sentinel
COPY migrations migrations
COPY alembic.ini .
ENV STATE_DIR=/app/state OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
EXPOSE 8000
CMD ["uvicorn", "sentinel.api:app", "--host", "0.0.0.0"]

FROM server
COPY --from=web /web/dist web/dist
