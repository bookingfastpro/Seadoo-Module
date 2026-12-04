#!/bin/sh
# Genere config.js au demarrage a partir des variables d'environnement.
# Lance automatiquement par l'image nginx (dossier /docker-entrypoint.d).
set -eu

: "${SUPABASE_URL:?Variable SUPABASE_URL manquante (ex. https://xxxx.supabase.co)}"
: "${SUPABASE_ANON_KEY:?Variable SUPABASE_ANON_KEY manquante (cle publique anon/publishable)}"

# Echappe pour une chaine JavaScript entre guillemets doubles.
js() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'; }

cat > /usr/share/nginx/html/config.js <<EOF
// Genere au demarrage du conteneur : ne pas modifier ici.
window.SEADOO_CONFIG = {
  supabaseUrl: "$(js "$SUPABASE_URL")",
  supabaseAnonKey: "$(js "$SUPABASE_ANON_KEY")",
  mqttUrl: "$(js "${MQTT_URL:-}")",
  mqttUser: "$(js "${MQTT_USER:-dashboard}")",
  mqttPass: "$(js "${MQTT_PASS:-}")",
};
EOF
echo "seadoo: config.js genere pour $SUPABASE_URL"
