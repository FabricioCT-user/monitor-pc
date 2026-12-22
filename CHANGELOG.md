# Changelog

Todos los cambios relevantes de este proyecto se documentan en este archivo.

El formato está basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/),
y este proyecto sigue [Versionado Semántico](https://semver.org/lang/es/).

## [Sin publicar]

### Corregido
- Un sensor o una GPU con lecturas vacías, `NaN` o infinitas ya no rompe el programa ni oculta los demás; `--json` es siempre JSON válido.
- La salida de `nvidia-smi` se lee como CSV: comas en el nombre, líneas de aviso y bytes raros ya no afectan a las otras GPU.
- Ctrl-C sin traza en cualquier momento; mensaje claro si falta `psutil`, si no se puede escribir la salida o si `--watch` es enorme.
- Batería: «estado desconocido» cuando el sistema no dice si está enchufada.
- La batería llena salía en rojo (y casi vacía, en verde) en la salida sencilla.
- En terminales de menos de 50 columnas se usa la salida sencilla, que no corta los porcentajes.

## [1.1.0] - 2026-12-09

### Añadido
- Dependencia opcional `rich` (`extra [rich]` en `pyproject.toml`) para una vista enriquecida y sobria en terminal:
  - Panel de cabecera con host, sistema operativo, uptime y marca de tiempo.
  - Barras de uso coloreadas por umbral (verde, ámbar y rojo) para CPU, RAM, disco y batería.
  - Sección dedicada para temperaturas por sensor y estado de GPU.
  - Refresco sin parpadeo mediante `rich.live` al ejecutar con `--watch`.
- Opción CLI `--no-color` para desactivar el color y forzar la salida en texto plano.
- Fallback automático a la salida clásica en texto plano cuando `rich` no está instalado, la salida no es TTY, se pasa `--no-color` o se define `NO_COLOR`.
- Nuevos tests unitarios cubriendo `rich` presente y ausente, `--no-color`, `NO_COLOR`, salida no TTY, `rich.live` y recolección de sistema/uptime.
- Captura actualizada y anonimizada en `docs/demo.svg` generada con `rich.console.Console.save_svg`.

## [1.0.0] - 2026-12-09

### Añadido
- Monitor en terminal (`monitor-pc`) con métricas de CPU, RAM, disco, batería, temperaturas por sensor y GPU NVIDIA opcional mediante `nvidia-smi`.
- Modos de salida en tabla con colores ANSI (con soporte para `NO_COLOR`), JSON (`--json`) y refresco periódico (`--watch N`).
- Suite de tests unitarios con `unittest` (`test_monitor.py`) sin dependencia de hardware real, compatible con `pytest`.
- Empaquetado estándar en `pyproject.toml`, licencia MIT y workflow de GitHub Actions para Python 3.11, 3.12 y 3.13.
- Configuración de linting con `ruff` en `pyproject.toml` y comprobación automática en CI.
- Documentación en `README.md` con badges de estado y captura SVG de ejemplo (`docs/demo.svg`).

[1.1.0]: https://github.com/FabricioCT-user/monitor-pc/releases/tag/v1.1.0
[1.0.0]: https://github.com/FabricioCT-user/monitor-pc/releases/tag/v1.0.0
