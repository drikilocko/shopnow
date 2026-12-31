# Image de production du comparateur — à construire depuis la racine du dépôt :
#   docker build -f comparateur/deploiement/Dockerfile -t comparateur .
#   docker run -p 8080:8080 -e COMPARATEUR_SECRET=... comparateur
# Pas de Playwright ni de navigateur : les sources « navigateur local » sont désactivées en production.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    COMPARATEUR_MODE=production \
    COMPARATEUR_DONNEES=/data \
    PORT=8080

WORKDIR /app
COPY comparateur/requirements-prod.txt /tmp/requirements-prod.txt
RUN pip install -r /tmp/requirements-prod.txt \
 && useradd --create-home --uid 10001 comparateur \
 && mkdir -p /data && chown comparateur:comparateur /data

COPY --chown=comparateur:comparateur comparateur /app/comparateur
# Jamais de secrets, de données locales ni de profil de navigateur dans l'image
RUN rm -rf /app/comparateur/.env /app/comparateur/donnees /app/comparateur/flux_urls.txt \
           /app/comparateur/extension /app/comparateur/tests

USER comparateur
EXPOSE 8080
HEALTHCHECK --interval=60s --timeout=5s --start-period=20s \
  CMD python -c "import os,urllib.request;urllib.request.urlopen('http://127.0.0.1:%s/sante' % os.environ.get('PORT','8080'),timeout=4)" || exit 1
CMD ["sh", "-c", "exec waitress-serve --listen=0.0.0.0:${PORT} --threads=16 comparateur.wsgi:app"]
