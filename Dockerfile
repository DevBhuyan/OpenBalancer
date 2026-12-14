FROM python:3.11-slim AS build
WORKDIR /src
COPY pyproject.toml ./
COPY openbalancer/ openbalancer/
COPY favicon_io/ favicon_io/
RUN python -m venv /opt/venv \
    && /opt/venv/bin/python -m pip install --no-cache-dir . \
    && /opt/venv/bin/python -m pip check

FROM python:3.11-slim
COPY --from=build /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPENBALANCER_HOST=0.0.0.0
RUN install -d -m 0700 -o 10001 -g 10001 /state
WORKDIR /state
USER 10001:10001
EXPOSE 8000
# A fresh installation has no providers yet and reports "degraded" with HTTP 200.
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import http.client; c = http.client.HTTPConnection('127.0.0.1', 8000, timeout=3); c.request('GET', '/health'); exit(c.getresponse().status != 200)"]
CMD ["python", "-m", "openbalancer"]
