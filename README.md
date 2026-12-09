# monitor-pc

[![Tests](https://github.com/FabricioCT-user/monitor-pc/actions/workflows/tests.yml/badge.svg)](https://github.com/FabricioCT-user/monitor-pc/actions/workflows/tests.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/downloads/)

Mini monitor del PC en terminal escrito en Python para consultar de un vistazo CPU, RAM, disco, batería, temperaturas y GPU NVIDIA (opcional).

![Captura de monitor-pc en terminal](docs/demo.svg)

## Instalación

Requiere Python 3.11 o superior y `psutil`. De forma opcional admite `rich` (`[rich]`) para una vista enriquecida en terminal.

```bash
git clone https://github.com/FabricioCT-user/monitor-pc.git
cd monitor-pc
pip install .
```

Para instalar también la interfaz visual mejorada con `rich`:

```bash
pip install ".[rich]"
```

También puedes ejecutarlo directamente sin instalar el paquete (con `psutil`, y opcionalmente `rich`, disponibles en el entorno):

```bash
python3 monitor.py
```

## Uso

Si lo instalaste como paquete, tienes disponible el comando `monitor-pc`:

```bash
monitor-pc              # muestra la tabla una vez (enriquecida si rich está disponible)
monitor-pc --no-color   # fuerza la salida clásica en texto plano sin color
monitor-pc --json       # salida en formato JSON
monitor-pc --watch 1    # refresca cada segundo (Ctrl+C para salir)
```

## Opciones

- `--json`: imprime las métricas en JSON sin cambios. Con `--watch`, emite un objeto JSON por línea (útil para tuberías); sin `--watch`, lo formatea con indentación.
- `--watch N`: refresca la salida cada `N` segundos (debe ser un número finito mayor que `0`). Con `rich` en terminal usa `rich.live` para refrescar sin parpadeo; en modo plano limpia la pantalla entre iteraciones.
- `--no-color`: desactiva los colores y el formato `rich`, usando la salida en texto plano.
- `NO_COLOR`: si la variable de entorno tiene un valor no vacío, desactiva los colores y el formato `rich`, manteniendo la salida en texto plano.

Cuando `rich` está instalado y la salida es un terminal interactivo (TTY) con color habilitado, `monitor-pc` muestra un panel de cabecera (host, sistema operativo y uptime), barras de uso coloreadas por umbral (verde, ámbar y rojo) para CPU, RAM, disco y batería, y una sección dedicada para temperaturas y GPU. Si `rich` no está instalado o la salida no es un TTY, recurre automáticamente a la salida clásica en texto plano.

## Tests

La suite en [`test_monitor.py`](test_monitor.py) usa `unittest` de la biblioteca estándar (compatible también con `pytest`) y no depende del hardware real:

- Simula `psutil` con un doble (`FakePs`) para probar CPU, batería ausente o desconectada, temperaturas (máximo por chip), información de sistema/uptime y el aislamiento de excepciones en los colectores.
- Inyecta funciones simuladas (`run` y `which`) en `collect_gpu` para cubrir GPU presente, ausente, fallos de `nvidia-smi`, timeouts, salidas corruptas y valores `[N/A]`.
- Valida el renderizado con `rich` presente y ausente (fallback a texto plano), `--no-color`, `NO_COLOR`, salida no TTY, `--json`, argumentos inválidos en `--watch` y la parada limpia ante `KeyboardInterrupt` (incluyendo `rich.live`).

Para ejecutarlos localmente:

```bash
python3 -m unittest -v
```

O con `pytest` si está instalado:

```bash
python3 -m pytest -v
```

## Limitaciones

- **Sistema operativo**: pensado y probado en **Linux** (sensores de temperatura y batería dependen de lo que exponga `psutil` en el kernel; en otros sistemas algunas secciones pueden mostrarse como `n/a`).
- **GPU NVIDIA opcional**: solo consulta GPUs NVIDIA invocando `nvidia-smi`. Si no hay GPU NVIDIA o `nvidia-smi` no está en el `PATH`, la sección `GPU` muestra `n/a` sin fallar.

## Origen

Proyecto de prueba desarrollado con subagentes (explorar, planificar, construir y revisar) y preparado posteriormente para publicación como repositorio de portfolio.

## Licencia

[MIT](LICENSE) © 2026 FabricioCT-user
