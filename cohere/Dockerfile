FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /bin/
ENV PYTHONUNBUFFERED=1 UV_HTTP_TIMEOUT=300 NVIDIA_DRIVER_CAPABILITIES=compute,utility
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg git curl ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY cohere/requirements.txt /tmp/requirements.txt
ARG TORCH_BACKEND
RUN uv venv /opt/model && uv pip install --no-cache --python /opt/model/bin/python \
    ${TORCH_BACKEND:+--torch-backend=${TORCH_BACKEND}} -r /tmp/requirements.txt

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project --no-default-groups --group worker
COPY common common
COPY backend/__init__.py backend/__init__.py
COPY worker worker
COPY cohere cohere
RUN uv sync --frozen --no-default-groups --group worker && useradd -m appuser \
    && mkdir -p /home/appuser/.cache/huggingface && chown -R appuser /home/appuser/.cache
ENV COHERE_PYTHON=/opt/model/bin/python COHERE_DEVICE=cuda
USER appuser
ENTRYPOINT ["sh", "cohere/start.sh"]
