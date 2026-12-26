ARG UV_IMAGE
ARG PYTHON_IMAGE
FROM ${UV_IMAGE} AS uv
FROM ${PYTHON_IMAGE} AS builder
COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /opt/cyberinvestors
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY uv.lock pyproject.toml ./
RUN uv sync --locked --no-dev --no-install-project

FROM ${PYTHON_IMAGE}
WORKDIR /opt/cyberinvestors
ENV PATH="/opt/cyberinvestors/.venv/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 10001 cyber
COPY --from=builder /opt/cyberinvestors/.venv /opt/cyberinvestors/.venv
COPY apps apps
COPY nifds nifds
COPY deploy deploy
COPY migrations migrations
COPY tests/fixtures tests/fixtures
USER cyber
CMD ["uvicorn","apps.api.main:app","--host","0.0.0.0","--port","8000","--no-access-log","--ws-max-size","8192"]
