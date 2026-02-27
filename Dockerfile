# ──────────────────────────────────────────────────
#  QuantClaw Docker — Quantum-Secure Sandbox
# ──────────────────────────────────────────────────
FROM python:3.12-slim

# Non-root user
RUN groupadd -r quantclaw && useradd -r -g quantclaw -m quantclaw

WORKDIR /app

# Install deps first (layer cache)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy source
COPY *.py ./
COPY config.json .
COPY skills/ ./skills/

# Sandbox workspace + data dir
RUN mkdir -p /app/workspace /app/data && \
    chown -R quantclaw:quantclaw /app/workspace /app/data

USER quantclaw
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/')" || exit 1

# Default: web dashboard. Override with: docker run ... python cli.py
CMD ["python", "web_app.py"]
