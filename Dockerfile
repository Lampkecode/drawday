# DrawDay — one image for both web and worker (different commands).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# System deps: WeasyPrint (Phase 2) needs pango/cairo — installed now so the
# image is stable across phases.
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf-2.0-0 shared-mime-info \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY pyproject.toml ./
COPY . .
RUN pip install --no-cache-dir .[prod]

RUN SECRET_KEY=collectstatic-placeholder python manage.py collectstatic --noinput

EXPOSE 8000
# Migrations are append-only and safe to run at boot; the post-migrate hook
# also (re)applies Postgres RLS policies.
CMD ["sh", "-c", "python manage.py migrate --noinput && gunicorn config.wsgi:application --bind 0.0.0.0:8000 --workers 3"]
