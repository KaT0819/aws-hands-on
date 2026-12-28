# AgentCore Runtime（ARM64）で動かすコンテナ。Python 3.15 を使う。
FROM public.ecr.aws/docker/library/python:3.15-slim-trixie

# 依存の導入に uv を使う。版は uv.lock で固定している。
RUN pip install --no-cache-dir uv

WORKDIR /app

# uv の動作の設定。仮想環境を /app/.venv に作り、キャッシュを残さない。出力はすぐにログへ流す。
ENV UV_NO_CACHE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_NO_PROGRESS=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

# 先に依存だけを入れる。コードを変えても、この層は作り直されない。
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

# エージェントのコードを入れる。COPY は、PC の上のファイルの権限をそのまま写し、所有者を root にする。
# PC の上で所有者しか読めない権限（600）になっていると、下の agent の利用者が読めず、起動に失敗する。
# どの PC でビルドしても同じになるように、読み取りの権限（644）を指定して写す。
COPY --chmod=644 main.py s3_check.py ./

# root 以外の利用者で動かす。
RUN useradd -m -u 1000 agent
USER agent

# AgentCore Runtime が呼ぶ HTTP のポート。
EXPOSE 8080

# エージェントを起動する。
CMD ["python", "main.py"]
