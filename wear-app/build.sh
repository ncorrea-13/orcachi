#!/usr/bin/env bash
# Compila el APK de debug en un contenedor de Podman. La configuración sale de ../.env.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p dist
exec podman compose --env-file ../.env -f compose.yaml run --rm apk
