FROM python:3.13-slim-bookworm

LABEL \
  io.hass.version="0.6.0" \
  io.hass.type="app" \
  io.hass.arch="aarch64|amd64"

ENV PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir --only-binary=:all: -r requirements.txt
COPY app/ app/
CMD ["python3", "-m", "app.main"]
