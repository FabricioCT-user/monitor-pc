# monitor-pc

[![Tests](https://github.com/FabricioCT-user/monitor-pc/actions/workflows/tests.yml/badge.svg)](https://github.com/FabricioCT-user/monitor-pc/actions/workflows/tests.yml)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/downloads/)

Mini monitor del PC en terminal escrito en Python para consultar de un vistazo CPU, RAM, disco, batería, temperaturas y GPU NVIDIA (opcional).

```text
== Monitor PC  2026-12-09 15:20:09 ==
CPU     53.7%  (16 nucleos)
RAM     38.8%  5.9 GB / 15.3 GB
Disco   0.0%  0.0 B / 7.7 GB  (/)
Bateria 97.0%  enchufada
Temps   acpitz 28C  nvme 36C  coretemp 65C  iwlwifi_1 48C
GPU     n/a
```

## Instalación

Requiere Python 3.11 o superior y `psutil`.

```bash
git clone https://github.com/FabricioCT-user/monitor-pc.git
cd monitor-pc
pip install .
```

También puedes ejecutarlo directamente sin instalar el paquete (con `psutil` disponible en el entorno):

```bash
python3 monitor.py
```

## Uso

Si lo instalaste como paquete, tienes disponible el comando `monitor-pc`:

```bash
monitor-pc              # muestra la tabla una vez
monitor-pc --json       # salida en formato JSON
monitor-pc --watch 1    # refresca cada segundo (Ctrl+C para salir)
```

## Opciones

- `--json`: imprime las métricas en JSON. Con `--watch`, emite un objeto JSON por línea (útil para tuberías); sin `--watch`, lo formatea con indentación.
- `--watch N`: refresca la salida cada `N` segundos (debe ser un número finito mayor que `0`). En terminal limpia la pantalla entre iteraciones.
- `NO_COLOR`: si la variable de entorno tiene un valor no vacío, desactiva los colores ANSI en la tabla.

## Tests

La suite en [`test_monitor.py`](test_monitor.py) usa `unittest` de la biblioteca estándar (compatible también con `pytest`) y no depende del hardware real:

- Simula `psutil` con un doble (`FakePs`) para probar CPU, batería ausente o desconectada, temperaturas (máximo por chip) y el aislamiento de excepciones en los colectores.
- Inyecta funciones simuladas (`run` y `which`) en `collect_gpu` para cubrir GPU presente, ausente, fallos de `nvidia-smi`, timeouts, salidas corruptas y valores `[N/A]`.
- Valida el renderizado con y sin color, `NO_COLOR`, `--json`, argumentos inválidos en `--watch` y la parada limpia ante `KeyboardInterrupt`.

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
