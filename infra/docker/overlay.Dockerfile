# Dockerfile for the overlay service. Build context is the repository root:
#   docker build -f infra/docker/overlay.Dockerfile .
# The root package installs the frozen contracts and receipts_common; the
# service package is installed on top of it.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY pyproject.toml setup.cfg ./
COPY contracts ./contracts
COPY services/common ./services/common
COPY services/generator ./services/generator
RUN pip install .

COPY services/overlay ./services/overlay
RUN pip install ./services/overlay

RUN useradd --uid 65532 --no-create-home app
USER 65532:65532

CMD ["python", "-m", "overlay"]
