#!/bin/bash
# Instala o actualiza Capacitame en Debian. Correr como root dentro de la carpeta del proyecto:
#   bash deploy/instalar.sh                          -> por IP: http://IP-del-servidor/capacitame/, Python directo en el puerto 80 (sin HTTPS)
#   bash deploy/instalar.sh capacitame.dominio.com   -> con dominio: Caddy delante con HTTPS automatico (el dominio debe apuntar aqui)
set -euo pipefail
DOMINIO="${1:-}"
APP="$(cd "$(dirname "$0")/.." && pwd)"
if [ -n "$DOMINIO" ]; then PUERTO=8010; HOST=127.0.0.1; PREFIJO=""; else PUERTO=80; HOST=0.0.0.0; PREFIJO=/capacitame; fi

if ! systemctl is-active --quiet capacitame && ss -ltn | grep -q ":$PUERTO "; then
  echo "ERROR: el puerto $PUERTO ya esta en uso por otro programa. No se instalo nada."; exit 1
fi

if [ -n "$DOMINIO" ]; then
  # el certificado solo se emite si el dominio ya apunta a este servidor
  IP_DOMINIO="$(getent hosts "$DOMINIO" | awk '{print $1}' | head -1)"
  if [ -z "$IP_DOMINIO" ] || ! hostname -I | tr ' ' '\n' | grep -qx "$IP_DOMINIO"; then
    echo "ERROR: $DOMINIO apunta a '${IP_DOMINIO:-nada}', no a este servidor. Pide el registro A en el DNS y espera a que se propague."
    exit 1
  fi
fi

PY="$(command -v python3)"
# un python instalado dentro de /root o /home no es accesible para el usuario del servicio: usar el del sistema
case "$PY" in /root/*|/home/*) PY=/usr/bin/python3 ;; esac
[ -x "$PY" ] || { echo "ERROR: no se encontro python3 utilizable ($PY)"; exit 1; }

id capacitame >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin capacitame
mkdir -p "$APP/videos" "$APP/respaldos"
chown capacitame:capacitame "$APP" "$APP/respaldos"
if [ -f "$APP/capacitame.db" ]; then chown capacitame:capacitame "$APP"/capacitame.db*; fi

r() { sed "s#__APP__#$APP#g; s#__PUERTO__#$PUERTO#g; s#__HOST__#$HOST#g; s#__PREFIJO__#$PREFIJO#g; s#__PY__#$PY#g; s#__DOMINIO__#$DOMINIO#g" "$APP/deploy/$1"; }
r capacitame.service > /etc/systemd/system/capacitame.service

# respaldo diario 2:30 am, se guardan 30 dias
cat > /etc/cron.d/capacitame <<EOF
30 2 * * * capacitame cd $APP && $PY -c "import sqlite3,datetime; sqlite3.connect('capacitame.db').backup(sqlite3.connect('respaldos/'+str(datetime.date.today())+'.db'))" && find respaldos -name '*.db' -mtime +30 -delete
EOF

if [ ! -f "$APP/capacitame.db" ]; then
  echo "=== Primera instalacion: ANOTA la contrasena del admin ==="
  runuser -u capacitame -- "$PY" "$APP/server.py" --reset-admin
fi

systemctl daemon-reload
systemctl enable -q capacitame
systemctl restart capacitame   # con dominio pasa al puerto interno 8010 y libera el 80 para Caddy
sleep 2
systemctl is-active --quiet capacitame || { echo "ERROR: Capacitame no arranco. Revisa: journalctl -u capacitame -n 30"; exit 1; }

if [ -n "$DOMINIO" ]; then
  # Caddy: un solo binario oficial; saca y renueva solo el certificado de Let's Encrypt (no depende de apt)
  if [ ! -x /usr/local/bin/caddy ]; then
    curl -fsSL "https://caddyserver.com/api/download?os=linux&arch=amd64" -o /usr/local/bin/caddy
    chmod +x /usr/local/bin/caddy
  fi
  id caddy >/dev/null 2>&1 || useradd --system --home-dir /var/lib/caddy --create-home --shell /usr/sbin/nologin caddy
  mkdir -p /etc/caddy
  r Caddyfile > /etc/caddy/Caddyfile
  cp "$APP/deploy/caddy.service" /etc/systemd/system/caddy.service
  systemctl daemon-reload
  systemctl enable -q caddy
  systemctl restart caddy
  sleep 5
  systemctl is-active --quiet caddy || { echo "ERROR: Caddy no arranco. Revisa: journalctl -u caddy -n 30"; exit 1; }
  echo "Listo: https://$DOMINIO  (el primer acceso puede tardar unos segundos mientras se emite el certificado)"
else
  echo "Listo: http://$(hostname -I | awk '{print $1}')$PREFIJO/"
fi
