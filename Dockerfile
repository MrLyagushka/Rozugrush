FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1
WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY rozugrush ./rozugrush

RUN useradd -r -u 10001 bot && mkdir -p /data && chown bot /data
USER bot

CMD ["python", "-m", "rozugrush"]
