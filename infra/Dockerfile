# Container for AgentCore Runtime (container build), ECS Fargate, or any host.
# AgentCore requires an ARM64 image. Build from the project root:
#
#   docker buildx build --platform linux/arm64 -f infra/Dockerfile -t sql-agent:arm64 --load .
#   docker run --platform linux/arm64 -p 8080:8080 --env-file .env sql-agent:arm64
#
# Serves POST /invocations and GET /ping on port 8080.

FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    DOCKER_CONTAINER=1 \
    SQL_AGENT_DATA_DIR=/app/data

COPY pyproject.toml README.md ./
COPY src ./src
COPY app ./app
RUN pip install ".[aws]"

# Run as a non-root user
RUN useradd --create-home agent && mkdir -p /app/data && chown -R agent /app
USER agent

EXPOSE 8080
CMD ["python", "-m", "app.agentcore_main"]
