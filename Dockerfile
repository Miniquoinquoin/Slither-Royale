FROM node:22-alpine AS client
WORKDIR /client
COPY client/slither-client/package.json client/slither-client/package-lock.json ./
RUN npm ci
COPY client/slither-client/ ./
RUN npm run build

FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

COPY pyproject.toml ./
COPY core/ core/
COPY server/ server/
COPY accounts/ accounts/
COPY game/ game/
COPY rl/ rl/

RUN pip install -e .

COPY manage.py manage.py
COPY templates/ templates/
COPY --from=client /client/dist client/slither-client/dist

RUN useradd --create-home app \
    && mkdir -p staticfiles media \
    && chown app staticfiles media
USER app

COPY docker/entrypoint.sh /entrypoint.sh
ENTRYPOINT ["/entrypoint.sh"]
EXPOSE 8000
CMD ["daphne", "-b", "0.0.0.0", "-p", "8000", "server.asgi:application"]