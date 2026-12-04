# Tableau de bord Sea-Doo : site statique servi par nginx.
# config.js est genere au demarrage du conteneur a partir des variables
# d'environnement (voir docker/40-seadoo-config.sh) : aucune cle dans l'image.
FROM nginx:1.27-alpine

COPY docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY docker/40-seadoo-config.sh /docker-entrypoint.d/40-seadoo-config.sh
RUN chmod +x /docker-entrypoint.d/40-seadoo-config.sh

COPY index.html decode.js sw.js manifest.webmanifest /usr/share/nginx/html/
COPY app /usr/share/nginx/html/app
COPY icons /usr/share/nginx/html/icons

EXPOSE 80
HEALTHCHECK --interval=30s --timeout=3s CMD wget -q -O /dev/null http://127.0.0.1/healthz || exit 1
