FROM docker.io/python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN pip install --no-cache-dir "psycopg[binary]==3.3.10" \
    && useradd --uid 1000 --gid 100 --create-home --shell /usr/sbin/nologin reconciler

COPY --chown=1000:100 app /app/app

USER 1000:100
EXPOSE 8080

ENTRYPOINT ["python3", "-m", "app.main"]
