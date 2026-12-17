FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
ENV PYTHONUTF8=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt /opt/requirements.txt
RUN python -m pip install --retries 2 --timeout 25 --no-cache-dir --only-binary=:all: --require-hashes -r /opt/requirements.txt
WORKDIR /app
ENV HOME=/work TMPDIR=/tmp PAPER2LAB_DB=/work/sandbox.sqlite3
USER 65532:65532
