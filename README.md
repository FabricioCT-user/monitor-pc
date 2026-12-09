# monitor-pc

Mini monitor del PC en Python (CPU, RAM, disco, batería, temperaturas, GPU NVIDIA opcional).
Proyecto de prueba hecho con subagentes (explorar, planificar, construir, revisar).

    python3 monitor.py              # tabla una vez
    python3 monitor.py --json       # JSON
    python3 monitor.py --watch 1    # refresca cada segundo (Ctrl+C para salir)

Requiere psutil. Tests: `pytest` (18 tests).
