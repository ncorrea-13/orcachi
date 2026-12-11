#!/usr/bin/env bash
# Verificación de red del reloj (PLAN §5.0.5). Corre en la notebook.
# Usa `adb forward` contra el SOCKS5 de TailSocks, así no hace falta Termux.
#
# Variables (todas opcionales):
#   WATCH_HOST    nombre del reloj en la tailnet          (default: sm-r920)
#   WATCH_SERIAL  serial de adb, ip:puerto                (default: el único dispositivo)
#   SOCKS_PORT    puerto SOCKS5 del reloj; si falta, se detecta
#   TEST_PORT     puerto del demonio                      (default: 8765)
#   DENY_PORT     puerto que la ACL debe bloquear         (default: 8766)
#   LATENCY_MAX   límite en ms para la mediana            (default: 100)
set -u

WATCH_HOST=${WATCH_HOST:-sm-r920}
TEST_PORT=${TEST_PORT:-8765}
DENY_PORT=${DENY_PORT:-8766}
LATENCY_MAX=${LATENCY_MAX:-100}
FWD_PORT=${FWD_PORT:-18002}
ADB=(adb)
[ -n "${WATCH_SERIAL:-}" ] && ADB=(adb -s "$WATCH_SERIAL")

for cmd in tailscale adb curl jq python3; do
  command -v "$cmd" >/dev/null || { echo "falta: $cmd" >&2; exit 2; }
done

WORK=$(mktemp -d)
SRV_PID=""
cleanup() {
  [ -n "$SRV_PID" ] && kill "$SRV_PID" 2>/dev/null
  "${ADB[@]}" forward --remove "tcp:$FWD_PORT" >/dev/null 2>&1
  rm -rf "$WORK"
}
trap cleanup EXIT

PASS=0 FAIL=0
ok()   { printf '  [ok]    %s\n' "$1"; PASS=$((PASS + 1)); }
bad()  { printf '  [falla] %s\n' "$1"; FAIL=$((FAIL + 1)); }
info() { printf '  [info]  %s\n' "$1"; }

MY_IP=$(tailscale ip -4 | head -1)
[ -n "$MY_IP" ] || { echo "la notebook no tiene IP de tailscale" >&2; exit 2; }
echo "notebook: $MY_IP   reloj: $WATCH_HOST"

echo "1. tailnet"
PEER=$(tailscale status --json | jq -c --arg h "$WATCH_HOST" \
  '.Peer[] | select((.HostName|ascii_downcase) == ($h|ascii_downcase))')
if [ -z "$PEER" ]; then
  bad "el reloj no aparece en tailscale status"
else
  if [ "$(jq -r .Online <<<"$PEER")" = true ]; then ok "online"; else bad "offline"; fi
  WATCH_IP=$(jq -r '.TailscaleIPs[0]' <<<"$PEER")
  PING=$(tailscale ping -c 3 --timeout 5s "$WATCH_IP" 2>&1 | tail -1)
  case "$PING" in
    *DERP*|*derp*) bad "ping por relay, no directo: $PING" ;;
    pong*)         ok "ping directo: $PING" ;;
    *)             bad "ping sin respuesta: $PING" ;;
  esac
fi

echo "2. servidor de prueba en $MY_IP:$TEST_PORT"
echo orcachi-ok >"$WORK/index.html"
if ss -ltn | awk '{print $4}' | rg -qx "$MY_IP:$TEST_PORT"; then
  bad "el puerto $TEST_PORT ya está en uso en $MY_IP; liberalo y repetí"
  exit 1
fi
python3 -I -m http.server "$TEST_PORT" --bind "$MY_IP" --directory "$WORK" >/dev/null 2>&1 &
SRV_PID=$!
sleep 1

echo "3. reloj -> notebook por el proxy SOCKS5"
"${ADB[@]}" get-state >/dev/null 2>&1 || { bad "adb no ve el reloj"; exit 1; }
via_socks() { # via_socks <puerto local> <url> [timeout]
  curl -s -m "${3:-6}" -o /dev/null -w '%{http_code}' \
    --socks5-hostname "127.0.0.1:$1" "$2" 2>/dev/null
}
URL="http://$MY_IP:$TEST_PORT/"
SOCKS_PORT=${SOCKS_PORT:-}
if [ -z "$SOCKS_PORT" ]; then
  for p in $("${ADB[@]}" shell 'ss -ltn' 2>/dev/null | awk '$4 ~ /^127\.0\.0\.1:/ {sub(/.*:/,"",$4); print $4}'); do
    "${ADB[@]}" forward "tcp:$FWD_PORT" "tcp:$p" >/dev/null 2>&1
    if [ "$(via_socks "$FWD_PORT" "$URL" 4)" = 200 ]; then SOCKS_PORT=$p; break; fi
  done
fi
if [ -z "$SOCKS_PORT" ]; then
  bad "no encontré un SOCKS5 que llegue a $URL (¿TailSocks en modo proxy y logueado?)"
else
  "${ADB[@]}" forward "tcp:$FWD_PORT" "tcp:$SOCKS_PORT" >/dev/null
  info "SOCKS5 del reloj en 127.0.0.1:$SOCKS_PORT"
  if [ "$(via_socks "$FWD_PORT" "$URL")" = 200 ]; then ok "HTTP 200 desde $URL"; else bad "sin respuesta desde $URL"; fi

  : >"$WORK/lat"
  for _ in 1 2 3 4 5; do
    curl -s -m 6 -o /dev/null -w '%{time_total}\n' \
      --socks5-hostname "127.0.0.1:$FWD_PORT" "$URL" >>"$WORK/lat"
  done
  MED=$(sort -n "$WORK/lat" | sed -n 3p | awk '{printf "%d", $1 * 1000}')
  info "latencia (5 muestras, ms): $(awk '{printf "%d ", $1 * 1000}' "$WORK/lat")"
  info "incluye el salto de adb forward; desde dentro del reloj da menos"
  if [ "${MED:-9999}" -lt "$LATENCY_MAX" ]; then ok "mediana ${MED} ms < $LATENCY_MAX"; else bad "mediana ${MED} ms >= $LATENCY_MAX"; fi

  echo "4. ACL: el reloj no debe llegar a otros puertos"
  # Un puerto bloqueado por la ACL expira (el paquete se descarta); uno permitido responde o rechaza al instante.
  T0=$(date +%s)
  via_socks "$FWD_PORT" "http://$MY_IP:$DENY_PORT/" 8 >/dev/null
  DT=$(( $(date +%s) - T0 ))
  if [ "$DT" -ge 6 ]; then
    ok "puerto $DENY_PORT bloqueado (expiró a los ${DT}s)"
  else
    bad "puerto $DENY_PORT llegó a la notebook en ${DT}s: la ACL no lo descarta"
  fi
fi

echo
if [ "$FAIL" -eq 0 ]; then
  echo "resultado: $PASS ok, 0 fallas -> network.mode = \"tailscale\""
else
  echo "resultado: $PASS ok, $FAIL fallas -> revisar; si no se resuelve, network.mode = \"lan\" (§5.0.6)"
  exit 1
fi
