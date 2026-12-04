FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/hf_cache

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Pre-download both Polish and English Wilga ONNX models (~48 MB total)
# so the container starts offline and responds immediately.
RUN python -c "import wilga; wilga.load('pl'); wilga.load('en')" && \
    chmod -R a+rX /app/hf_cache

COPY server.py .
COPY static ./static

EXPOSE 8000 10200

CMD ["python", "server.py"]
