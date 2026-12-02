FROM node:22-bookworm-slim
ARG CODEX_VERSION=0.164.0
ARG CLAUDE_VERSION=2.1.321
RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates git python3 ripgrep \
    && rm -rf /var/lib/apt/lists/* \
    && npm install --global "@openai/codex@${CODEX_VERSION}" "@anthropic-ai/claude-code@${CLAUDE_VERSION}" \
    && codex --version && claude --version
WORKDIR /opt/benchmark
COPY bench/ bench/
RUN chmod 700 /opt/benchmark
ENTRYPOINT ["python3", "-m", "bench.worker"]
