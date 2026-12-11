# Desarrollo

## Tests

```bash
cd daemon && /usr/bin/python3 -m unittest discover -s tests -t . -v
```

Los tests no usan red ni un Orca real.

## Correr en local

```bash
daemon/run.sh --check   # valida config y entorno
daemon/run.sh           # corre el demonio
```

Herramientas útiles:

- `tools/fake_watch.py` reproduce un PCM crudo de 16 kHz contra `/audio`.
- `tools/fake_orca_cli.py` simula la CLI de Orca. Se usa con `ORCACHI_ORCA_CLI` y `FAKE_AGENTS_FILE`.
- `tools/watch_agents.py` imprime transiciones de estado de agentes como las ve el demonio.
- `tools/net-check.sh` revisa el camino de red hasta el reloj.

Ejemplo con agentes simulados:

```bash
echo '[{"state":"waiting","repo":"proy","title":"Arreglar el test de login"}]' > /tmp/agents.json
FAKE_AGENTS_FILE=/tmp/agents.json ORCACHI_ORCA_CLI=tools/fake_orca_cli.py daemon/run.sh
```

## App del reloj

```bash
wear-app/build.sh
wear-app/install.sh
```

El build usa Podman y el wrapper de Gradle en `wear-app/`. El primer build baja Gradle, la plataforma del SDK de Android y las dependencias.

Los builds de debug aceptan broadcasts para forzar estado o gesto:

```bash
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es mood listening
adb shell am broadcast -n com.orcachi.orquita/.ConfigReceiver -a com.orcachi.CONFIG --es behavior glasses
```

## Estructura

- `daemon/`: demonio Python/aiohttp
- `wear-app/`: app Wear OS (Kotlin, Compose)
- `pipewire/`: config del micrófono virtual de PipeWire
- `tools/`: herramientas locales de prueba
- `docs/PLAN.md`: notas de diseño y mediciones
