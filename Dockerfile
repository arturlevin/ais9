FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir fastapi==0.115.12 uvicorn==0.34.2 asyncpg==0.30.0 aio-pika==9.5.5 httpx==0.28.1 PyJWT==2.10.1 prometheus-client==0.22.1 opentelemetry-exporter-otlp-proto-http==1.36.0
COPY *.py .
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
