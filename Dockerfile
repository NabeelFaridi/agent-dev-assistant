# Stage 1 — build/install dependencies
FROM python:3.11-slim AS builder

WORKDIR /app

RUN pip install --no-cache-dir uv

COPY pyproject.toml .
COPY src/ src/

RUN uv pip install --system --no-cache .

# Stage 2 — lean runtime image
FROM python:3.11-slim AS runtime

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

COPY src/ src/

# Create sandbox and logs directories
RUN mkdir -p /app/sandbox /app/logs

ENV MCP_SANDBOX_DIR=/app/sandbox
ENV LOG_DIR=/app/logs
ENV PYTHONUNBUFFERED=1

# Mount your sandbox: docker run -v $(pwd)/myproject:/app/sandbox ...
VOLUME ["/app/sandbox", "/app/logs"]

ENTRYPOINT ["python", "-m", "src.orchestrator"]
CMD ["--help"]
