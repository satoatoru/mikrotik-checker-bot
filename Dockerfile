FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY mikrotik_bot ./mikrotik_bot

# devices.toml is mounted, never baked into the image; passwords come from --env-file:
#   docker run -d --env-file .env -e DEVICES_FILE=/data/devices.toml -v "$(pwd)/data:/data" mikrotik-bot
CMD ["python", "-m", "mikrotik_bot"]
