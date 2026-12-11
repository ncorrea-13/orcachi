#!/usr/bin/env bash
# Lanza el demonio de Orcachi. Carga ../.env si existe; lo que ya esté exportado (ORCACHI_*) tiene prioridad.
# Usa el Python del sistema (tiene aiohttp); se cambia con ORCACHI_PYTHON.
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)

if [[ -f "$ROOT/.env" ]]; then
  ambient=$(export -p | sed -n '/^declare -x ORCACHI_/p')
  set -a
  # shellcheck disable=SC1091
  . "$ROOT/.env"
  set +a
  eval "$ambient"
fi

export PYTHONPATH="$ROOT/daemon${PYTHONPATH:+:$PYTHONPATH}"
exec "${ORCACHI_PYTHON:-/usr/bin/python3}" -m orcachi "$@"
