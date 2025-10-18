# syntax=docker/dockerfile:1
FROM python:3.11-slim

# Install system deps: tesseract, poppler-utils, and build essentials for some pip wheels
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    poppler-utils \
    build-essential \
    libgl1 \
    libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Collect static (placeholder) and run server
EXPOSE 8000
CMD ["/bin/sh", "-c", "python manage.py migrate --noinput ; python manage.py collectstatic --noinput || true ; gunicorn invoice_ai.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 210 --graceful-timeout 45"]
