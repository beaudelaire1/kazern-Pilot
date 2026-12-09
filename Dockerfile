# syntax=docker/dockerfile:1.7
# Image unique pour le web, le worker et le planificateur (spec 21.1, 21.3).

# --- 1. Feuille de style (Tailwind) ----------------------------------------------
FROM node:22-alpine AS css
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY assets ./assets
COPY templates ./templates
COPY kazern ./kazern
COPY static ./static
RUN npm run css

# --- 2. Application Django ----------------------------------------------------------
FROM python:3.12-slim AS app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Bibliothèques système de WeasyPrint (PDF, spec 21.1).
RUN apt-get update \
 && apt-get install -y --no-install-recommends libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
 && rm -rf /var/lib/apt/lists/*

RUN groupadd --system kazern && useradd --system --gid kazern --home /app kazern

WORKDIR /app
COPY requirements/base.txt requirements/base.txt
RUN pip install -r requirements/base.txt

COPY --chown=kazern:kazern . .
COPY --from=css --chown=kazern:kazern /app/static/css/kazern.css static/css/kazern.css

ARG KAZERN_VERSION=dev
ENV KAZERN_VERSION=${KAZERN_VERSION}

# collectstatic n'a besoin d'aucun secret réel ni de base de données.
RUN DJANGO_SECRET_KEY=collectstatic DATABASE_URL=sqlite:///tmp/build.sqlite3 \
    python manage.py collectstatic --noinput -v0 \
 && mkdir -p /app/media && chown -R kazern:kazern /app/media /app/staticfiles

USER kazern
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/sante/', timeout=4).status == 200 else 1)"

ENTRYPOINT ["/app/docker/entrypoint.sh"]
CMD ["web"]
