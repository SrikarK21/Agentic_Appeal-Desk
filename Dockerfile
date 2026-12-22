FROM python:3.11-slim

WORKDIR /app

RUN pip install uv --quiet

# Install deps before copying source so this layer is cached when only src/ changes
COPY pyproject.toml .
COPY src/ ./src/
RUN uv pip install --system --no-cache .

COPY . .

# Default command overridden per-service in docker-compose.yml
CMD ["uvicorn", "src.mcp.record_server:app", "--host", "0.0.0.0", "--port", "8001"]
