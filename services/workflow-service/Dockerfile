# Build from the repository root: docker build -f services/workflow-service/Dockerfile .
FROM python:3.15-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /service

COPY services/workflow-service/requirements.txt ./
RUN pip install -r requirements.txt
COPY shared /tmp/shared
# pip isn't needed to run the service, and brings its own copies of libraries that need security updates.
RUN pip install --no-deps /tmp/shared && rm -rf /tmp/shared && pip uninstall --yes pip

RUN useradd --create-home --uid 10001 app && install -d -o app -g app /service/data
COPY services/workflow-service/alembic.ini ./
COPY services/workflow-service/migrations ./migrations
COPY services/workflow-service/app ./app

# A number, so that Kubernetes can see that it is not root.
USER 10001
EXPOSE 8005
HEALTHCHECK --interval=10s --timeout=5s --start-period=30s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8005/health/ready', timeout=4)"]
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8005"]
