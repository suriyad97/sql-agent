# Container for AgentCore Runtime (container build), ECS Fargate, or any host.
# AgentCore requires an ARM64 image. Build from the project root:
#
#   docker buildx build --platform linux/arm64 -f infra/Dockerfile -t sql-agent:arm64 --load .
#   docker run --platform linux/arm64 -p 8080:8080 --env-file .env sql-agent:arm64
#
# Serves POST /invocations and GET /ping on port 8080.
# Installs the exact versions in uv.lock (same as `uv sync --extra aws` locally).

FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /uvx /bin/

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    DOCKER_CONTAINER=1 \
    SQL_AGENT_DATA_DIR=/app/data \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

# Dependencies first, in their own layer, so code changes don't reinstall them
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --locked --no-dev --extra aws --no-install-project

COPY src ./src
COPY app ./app
RUN uv sync --locked --no-dev --extra aws --no-editable

# Run as a non-root user
RUN useradd --create-home agent && mkdir -p /app/data && chown -R agent /app
USER agent

EXPOSE 8080
CMD ["python", "-m", "app.agentcore_main"]
