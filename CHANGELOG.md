# Changelog

Todos los cambios relevantes de este proyecto se documentan en este archivo.

El formato está basado en [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/),
y este proyecto sigue [Versionado Semántico](https://semver.org/lang/es/).

## [1.0.0] - 2026-12-09

### Añadido
- Monitor en terminal (`monitor-pc`) con métricas de CPU, RAM, disco, batería, temperaturas por sensor y GPU NVIDIA opcional mediante `nvidia-smi`.
- Modos de salida en tabla con colores ANSI (con soporte para `NO_COLOR`), JSON (`--json`) y refresco periódico (`--watch N`).
- Suite de tests unitarios con `unittest` (`test_monitor.py`) sin dependencia de hardware real, compatible con `pytest`.
- Empaquetado estándar en `pyproject.toml`, licencia MIT y workflow de GitHub Actions para Python 3.11, 3.12 y 3.13.
- Configuración de linting con `ruff` en `pyproject.toml` y comprobación automática en CI.
- Documentación en `README.md` con badges de estado y captura SVG de ejemplo (`docs/demo.svg`).

[1.0.0]: https://github.com/FabricioCT-user/monitor-pc/releases/tag/v1.0.0
