FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home sales && mkdir runtime && chown sales:sales runtime
COPY backend backend
COPY frontend frontend
COPY evals evals
USER sales
EXPOSE 8086
CMD ["python", "-m", "uvicorn", "backend.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8086", "--workers", "1"]
