FROM python:3.12-slim

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY src ./src
COPY scripts ./scripts

# trades.db lives here; mount a volume to persist across deploys
RUN mkdir -p /app/data
VOLUME ["/app/data"]

CMD ["python", "-m", "scripts.run_bot"]
