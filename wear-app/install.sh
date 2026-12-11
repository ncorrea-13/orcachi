#!/usr/bin/env bash
# Instala el APK en el reloj y concede los permisos que la app necesita. Serial de adb: ORCACHI_ADB_SERIAL (../.env).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [[ -z "${ORCACHI_ADB_SERIAL:-}" && -f ../.env ]]; then
  ORCACHI_ADB_SERIAL=$(sed -n 's/^ORCACHI_ADB_SERIAL=//p' ../.env | head -1)
fi
: "${ORCACHI_ADB_SERIAL:?definir ORCACHI_ADB_SERIAL}"
APK=dist/orquita-debug.apk
PKG=com.orcachi.orquita
[[ -f "$APK" ]] || { echo "falta $APK: correr ./build.sh primero" >&2; exit 1; }

adb -s "$ORCACHI_ADB_SERIAL" install -r "$APK"
adb -s "$ORCACHI_ADB_SERIAL" shell pm grant "$PKG" android.permission.RECORD_AUDIO
adb -s "$ORCACHI_ADB_SERIAL" shell pm grant "$PKG" android.permission.POST_NOTIFICATIONS
# La app no debe dormirse con la pantalla apagada (PLAN §11, punto 8).
adb -s "$ORCACHI_ADB_SERIAL" shell dumpsys deviceidle whitelist +"$PKG" >/dev/null
echo "instalada: $PKG"
