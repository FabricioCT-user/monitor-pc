#!/usr/bin/env python3
"""Mini monitor del PC: CPU, RAM, disco, bateria, temperaturas y GPU (opcional)."""
import argparse
import functools
import json
import math
import os
import shutil
import subprocess
import sys
import time


def _ps():
    import psutil
    return psutil


def safe(name):
    """Garantiza que un collector nunca lance excepciones."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*a, **kw):
            try:
                return fn(*a, **kw)
            except Exception as e:  # noqa: BLE001
                return {"available": False, "error": f"{name}: {e}"}
        return wrapper
    return deco


@safe("cpu")
def collect_cpu(ps=None):
    ps = ps or _ps()
    out = {"available": True, "percent": ps.cpu_percent(interval=None),
           "cores": ps.cpu_count()}
    if hasattr(os, "getloadavg"):
        out["load_avg"] = list(os.getloadavg())
    return out


@safe("memory")
def collect_memory(ps=None):
    m = (ps or _ps()).virtual_memory()
    return {"available": True, "total": m.total, "used": m.used, "percent": m.percent}


@safe("disk")
def collect_disk(ps=None, path="/"):
    d = (ps or _ps()).disk_usage(path)
    return {"available": True, "path": path, "total": d.total,
            "used": d.used, "percent": d.percent}


@safe("battery")
def collect_battery(ps=None):
    fn = getattr(ps or _ps(), "sensors_battery", None)
    b = fn() if fn else None
    if b is None:
        return {"available": False}
    secs = b.secsleft if isinstance(b.secsleft, (int, float)) and b.secsleft >= 0 else None
    return {"available": True, "percent": b.percent,
            "plugged": b.power_plugged, "secs_left": secs}


@safe("temps")
def collect_temps(ps=None):
    fn = getattr(ps or _ps(), "sensors_temperatures", None)
    raw = fn() if fn else {}
    sensors = {chip: max(e.current for e in entries)
               for chip, entries in (raw or {}).items() if entries}
    if not sensors:
        return {"available": False}
    return {"available": True, "sensors": sensors}


GPU_CMD = ["nvidia-smi",
           "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
           "--format=csv,noheader,nounits"]


def _f(x):
    """float o None si nvidia-smi da '[N/A]' u otro valor no numerico."""
    try:
        return float(x)
    except ValueError:
        return None


@safe("gpu")
def collect_gpu(run=subprocess.run, which=shutil.which):
    if which("nvidia-smi") is None:
        return {"available": False}
    r = run(GPU_CMD, capture_output=True, text=True, timeout=3)
    if r.returncode != 0:
        return {"available": False, "error": "nvidia-smi fallo"}
    gpus = []
    for line in r.stdout.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        gpus.append({"name": p[0], "util": _f(p[1]), "mem_used": _f(p[2]),
                     "mem_total": _f(p[3]), "temp": _f(p[4])})
    return {"available": bool(gpus), "gpus": gpus}


def collect_all(ps=None, **gpu_kw):
    return {"timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "cpu": collect_cpu(ps), "memory": collect_memory(ps),
            "disk": collect_disk(ps), "battery": collect_battery(ps),
            "temps": collect_temps(ps), "gpu": collect_gpu(**gpu_kw)}


def _fmt_bytes(n):
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.1f} {u}"
        n /= 1024


def _paint(text, code, enabled):
    return f"\033[{code}m{text}\033[0m" if enabled else text


def _pct(v, color):
    if v is None:
        return _paint("n/a", "2", color)
    code = "32" if v < 60 else "33" if v <= 85 else "31"
    return _paint(f"{v:.1f}%", code, color)


def render_table(d, color=False):
    na = _paint("n/a", "2", color)
    rows = [f"== Monitor PC  {d['timestamp']} =="]

    def line(label, sec, fmt):
        rows.append(f"{label:<8}" + (fmt(sec) if sec.get("available") else na))

    line("CPU", d["cpu"], lambda s: f"{_pct(s['percent'], color)}  ({s['cores']} nucleos)")
    line("RAM", d["memory"], lambda s: f"{_pct(s['percent'], color)}  "
         f"{_fmt_bytes(s['used'])} / {_fmt_bytes(s['total'])}")
    line("Disco", d["disk"], lambda s: f"{_pct(s['percent'], color)}  "
         f"{_fmt_bytes(s['used'])} / {_fmt_bytes(s['total'])}  ({s['path']})")

    def bat(s):
        t = f", {s['secs_left'] // 60} min" if s["secs_left"] else ""
        return f"{_pct(s['percent'], color)}  {'enchufada' if s['plugged'] else 'descargando'}{t}"
    line("Bateria", d["battery"], bat)
    line("Temps", d["temps"], lambda s: "  ".join(f"{k} {v:.0f}C" for k, v in s["sensors"].items()))
    line("GPU", d["gpu"], lambda s: "; ".join(
        f"{g['name']} {_pct(g['util'], color)} "
        + (f"{g['temp']:.0f}C" if g["temp"] is not None else "n/a") for g in s["gpus"]))
    return "\n".join(rows)


def _silence_stdout():
    """Tras una tuberia rota, evita el error al vaciar stdout al salir."""
    try:
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
    except Exception:  # noqa: BLE001
        pass


def watch(interval, render, sleep=time.sleep, max_iter=None):
    n = 0
    try:
        while max_iter is None or n < max_iter:
            render()
            n += 1
            sleep(interval)
    except KeyboardInterrupt:
        print()
    except BrokenPipeError:
        _silence_stdout()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Mini monitor del PC")
    ap.add_argument("--json", action="store_true", help="salida JSON")
    ap.add_argument("--watch", type=float, metavar="N", help="refrescar cada N segundos")
    args = ap.parse_args(argv)
    if args.watch is not None and not (math.isfinite(args.watch) and args.watch > 0):
        ap.error("--watch debe ser un numero finito > 0")

    tty = sys.stdout.isatty()
    color = tty and not os.environ.get("NO_COLOR") and not args.json
    try:
        _ps().cpu_percent(interval=None)  # cebar: la primera llamada devuelve 0.0
    except Exception:  # noqa: BLE001
        pass
    time.sleep(0.2)

    def render():
        d = collect_all()
        if args.json:
            print(json.dumps(d) if args.watch else json.dumps(d, indent=2), flush=True)
            return
        if args.watch and tty:
            sys.stdout.write("\033[H\033[J")
        print(render_table(d, color), flush=True)

    try:
        if args.watch is None:
            render()
            return 0
        return watch(args.watch, render)
    except BrokenPipeError:
        _silence_stdout()
        return 0


if __name__ == "__main__":
    sys.exit(main())
