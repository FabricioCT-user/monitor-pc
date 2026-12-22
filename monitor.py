#!/usr/bin/env python3
"""Mini monitor del PC: CPU, RAM, disco, bateria, temperaturas y GPU (opcional)."""
import argparse
import contextlib
import csv
import functools
import json
import math
import os
import platform
import shutil
import socket
import subprocess
import sys
import time


def _ps():
    import psutil
    return psutil


def _num(x):
    """El numero si es finito; None con None, NaN, infinito o cualquier otra cosa."""
    ok = isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
    return x if ok else None


def _clean(text):
    """Sin caracteres de control: un nombre de chip o GPU no debe poder mover el cursor."""
    return "".join(c for c in str(text) if c.isprintable()).strip()


def _usage(percent, used=None, total=None, **extra):
    """Seccion con porcentaje; sin porcentaje no hay nada que ensenar."""
    percent = _num(percent)
    if percent is None:
        return {"available": False, "error": "lectura no valida"}
    return {"available": True, "percent": percent,
            "used": _num(used), "total": _num(total), **extra}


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
    percent = _num(ps.cpu_percent(interval=None))
    if percent is None:
        return {"available": False, "error": "lectura no valida"}
    out = {"available": True, "percent": percent, "cores": ps.cpu_count()}
    with contextlib.suppress(AttributeError, OSError):  # Windows no la tiene
        out["load_avg"] = list(os.getloadavg())
    return out


@safe("memory")
def collect_memory(ps=None):
    m = (ps or _ps()).virtual_memory()
    return _usage(m.percent, m.used, m.total)


@safe("disk")
def collect_disk(ps=None, path="/"):
    d = (ps or _ps()).disk_usage(path)
    return _usage(d.percent, d.used, d.total, path=path)


@safe("battery")
def collect_battery(ps=None):
    fn = getattr(ps or _ps(), "sensors_battery", None)
    b = fn() if fn else None
    if b is None or _num(b.percent) is None:
        return {"available": False}
    secs = _num(b.secsleft)
    if secs is not None and secs < 0:  # psutil usa negativos para «ilimitado» y «desconocido»
        secs = None
    return {"available": True, "percent": b.percent,
            "plugged": b.power_plugged, "secs_left": secs}


@safe("temps")
def collect_temps(ps=None):
    fn = getattr(ps or _ps(), "sensors_temperatures", None)
    raw = fn() if fn else {}
    sensors = {}
    for chip, entries in (raw or {}).items():
        temps = [e.current for e in entries if _num(e.current) is not None]
        if temps:
            sensors[_clean(chip)] = max(temps)
    if not sensors:
        return {"available": False}
    return {"available": True, "sensors": sensors}


GPU_CMD = ["nvidia-smi",
           "--query-gpu=name,utilization.gpu,memory.used,memory.total,temperature.gpu",
           "--format=csv,noheader,nounits"]


def _f(x):
    """float o None si nvidia-smi da '[N/A]' u otro valor no numerico."""
    try:
        return _num(float(x))
    except ValueError:
        return None


@safe("gpu")
def collect_gpu(run=subprocess.run, which=shutil.which):
    if which("nvidia-smi") is None:
        return {"available": False}
    r = run(GPU_CMD, capture_output=True, text=True, timeout=3,
            encoding="utf-8", errors="replace")
    if r.returncode != 0:
        return {"available": False, "error": "nvidia-smi fallo"}
    gpus = []
    for p in csv.reader(r.stdout.splitlines(), skipinitialspace=True):
        if len(p) != 5:  # linea vacia o aviso del controlador: no estropea las demas
            continue
        gpus.append({"name": _clean(p[0]), "util": _f(p[1]), "mem_used": _f(p[2]),
                     "mem_total": _f(p[3]), "temp": _f(p[4])})
    return {"available": bool(gpus), "gpus": gpus}


def collect_all(ps=None, **gpu_kw):
    return {"timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "cpu": collect_cpu(ps), "memory": collect_memory(ps),
            "disk": collect_disk(ps), "battery": collect_battery(ps),
            "temps": collect_temps(ps), "gpu": collect_gpu(**gpu_kw)}


def collect_sysinfo(ps=None):
    """Recopila host, sistema operativo y uptime sin fallar."""
    host = "n/a"
    with contextlib.suppress(OSError):
        host = _clean(socket.gethostname()) or "n/a"
    os_name = f"{platform.system()} {platform.release()}".strip() or "n/a"
    with contextlib.suppress(Exception):
        distro = platform.freedesktop_os_release().get("PRETTY_NAME") or ""
        if distro:
            os_name = f"{distro} · {platform.release()}"
    uptime = None
    with contextlib.suppress(Exception):
        fn = getattr(ps or _ps(), "boot_time", None)
        if fn:
            uptime = max(0.0, time.time() - fn())
    return {"host": host, "os": os_name, "uptime_secs": uptime}


def _fmt_uptime(secs):
    if secs is None:
        return "n/a"
    mins = int(secs // 60)
    hours, mins = divmod(mins, 60)
    days, hours = divmod(hours, 24)
    if days:
        return f"{days}d {hours:02d}h {mins:02d}m"
    if hours:
        return f"{hours}h {mins:02d}m"
    return f"{mins}m"


def _fmt_bytes(n):
    if n is None:
        return "n/a"
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return f"{n:.1f} {u}"
        n /= 1024


def _paint(text, code, enabled):
    return f"\033[{code}m{text}\033[0m" if enabled else text


def _pct(v, color, invert=False):
    if v is None:
        return _paint("n/a", "2", color)
    code = {"green": "32", "yellow": "33", "red": "31"}[_threshold_color(v, invert)]
    return _paint(f"{v:.1f}%", code, color)


def _cores(s):
    return f"{s['cores'] or '?'} nucleos"


def _plug_state(s):
    return {True: "enchufada", False: "descargando"}.get(s["plugged"], "estado desconocido")


def render_table(d, color=False):
    na = _paint("n/a", "2", color)
    rows = [f"== Monitor PC  {d['timestamp']} =="]

    def line(label, sec, fmt):
        rows.append(f"{label:<8}" + (fmt(sec) if sec.get("available") else na))

    line("CPU", d["cpu"], lambda s: f"{_pct(s['percent'], color)}  ({_cores(s)})")
    line("RAM", d["memory"], lambda s: f"{_pct(s['percent'], color)}  "
         f"{_fmt_bytes(s['used'])} / {_fmt_bytes(s['total'])}")
    line("Disco", d["disk"], lambda s: f"{_pct(s['percent'], color)}  "
         f"{_fmt_bytes(s['used'])} / {_fmt_bytes(s['total'])}  ({s['path']})")

    def bat(s):
        t = f", {s['secs_left'] // 60} min" if s["secs_left"] is not None else ""
        return f"{_pct(s['percent'], color, invert=True)}  {_plug_state(s)}{t}"
    line("Bateria", d["battery"], bat)
    line("Temps", d["temps"], lambda s: "  ".join(f"{k} {v:.0f}C" for k, v in s["sensors"].items()))
    line("GPU", d["gpu"], lambda s: "; ".join(
        f"{g['name']} {_pct(g['util'], color)} "
        + (f"{g['temp']:.0f}C" if g["temp"] is not None else "n/a") for g in s["gpus"]))
    return "\n".join(rows)


def _import_rich():
    """Importa componentes de rich bajo demanda; devuelve None si no esta instalado."""
    try:
        from rich import box
        from rich.console import Console, Group
        from rich.live import Live
        from rich.panel import Panel
        from rich.progress_bar import ProgressBar
        from rich.table import Table
        from rich.text import Text
    except ImportError:
        return None
    return {
        "box": box,
        "Console": Console,
        "Group": Group,
        "Live": Live,
        "Panel": Panel,
        "ProgressBar": ProgressBar,
        "Table": Table,
        "Text": Text,
    }


def _threshold_color(pct, invert=False):
    if pct is None:
        return "dim"
    if invert:
        return "green" if pct >= 50 else "yellow" if pct >= 20 else "red"
    return "green" if pct < 60 else "yellow" if pct <= 85 else "red"


def _temp_color(temp):
    if temp is None:
        return "dim"
    return "green" if temp < 65 else "yellow" if temp <= 80 else "red"


def _rich_bar(r, pct, width=16, invert=False):
    if pct is None:
        return r["Text"]("-" * width, style="dim")
    color = _threshold_color(pct, invert=invert)
    clamped = max(0.0, min(100.0, float(pct)))
    return r["ProgressBar"](
        total=100,
        completed=clamped,
        width=width,
        complete_style=color,
        finished_style=color,
        style="bright_black",
    )


def _cpu_detail(s):
    base = _cores(s)
    if "load_avg" in s:
        loads = ", ".join(f"{x:.2f}" for x in s["load_avg"])
        return f"{base} | carga {loads}"
    return base


def _bat_detail(s):
    state = _plug_state(s)
    if s["secs_left"] is not None:
        return f"{state}, {s['secs_left'] // 60} min"
    return state


def _gpu_line(Text, g):
    t = Text()
    t.append(f"{g['name']}  ")
    if g["util"] is None:
        t.append("n/a", style="dim")
    else:
        t.append(f"{g['util']:.1f}%", style=_threshold_color(g["util"]))
    if g.get("mem_used") is not None and g.get("mem_total") is not None:
        used = _fmt_bytes(g["mem_used"] * 1024 * 1024)
        total = _fmt_bytes(g["mem_total"] * 1024 * 1024)
        t.append(f"  {used} / {total}", style="dim")
    t.append("  ")
    if g["temp"] is None:
        t.append("n/a", style="dim")
    else:
        t.append(f"{g['temp']:.0f}C", style=_temp_color(g["temp"]))
    return t


def build_rich_view(d, sysinfo=None, r=None):
    """Construye la vista enriquecida de monitor-pc con Rich."""
    r = r or _import_rich()
    if r is None:
        raise RuntimeError("rich no esta instalado")
    info = sysinfo if sysinfo is not None else collect_sysinfo()
    box, Group, Panel, Table, Text = r["box"], r["Group"], r["Panel"], r["Table"], r["Text"]

    header_grid = Table.grid(expand=True)
    header_grid.add_column(ratio=1)
    header_grid.add_row(
        Text.assemble(
            ("Host ", "dim"), (info["host"], "bold"),
            ("   SO ", "dim"), (info["os"], ""),
            ("   Uptime ", "dim"), (_fmt_uptime(info["uptime_secs"]), ""),
        )
    )
    header_panel = Panel(
        header_grid,
        title=Text("monitor-pc", style="bold"),
        title_align="left",
        subtitle=Text(d["timestamp"], style="dim"),
        subtitle_align="right",
        border_style="bright_black",
        box=box.ROUNDED,
        padding=(0, 1),
    )

    usage = Table(
        box=None,
        show_header=True,
        header_style="bold dim",
        expand=True,
        padding=(0, 1),
        pad_edge=False,
    )
    usage.add_column("Recurso", style="bold", width=8, no_wrap=True)
    usage.add_column("Uso", width=16, no_wrap=True)
    usage.add_column("Valor", justify="right", width=7, no_wrap=True)
    usage.add_column("Detalle", style="dim", ratio=1)

    rows = [
        ("CPU", d["cpu"], _cpu_detail, False),
        ("RAM", d["memory"],
         lambda s: f"{_fmt_bytes(s['used'])} / {_fmt_bytes(s['total'])}", False),
        ("Disco", d["disk"],
         lambda s: f"{_fmt_bytes(s['used'])} / {_fmt_bytes(s['total'])}  ({s['path']})", False),
        ("Bateria", d["battery"], _bat_detail, True),
    ]
    for label, sec, detail_fn, invert in rows:
        if sec.get("available"):
            pct = sec["percent"]
            val = Text(f"{pct:.1f}%", style=_threshold_color(pct, invert=invert))
            usage.add_row(label, _rich_bar(r, pct, invert=invert), val, detail_fn(sec))
        else:
            usage.add_row(label, _rich_bar(r, None), Text("n/a", style="dim"), "n/a")

    usage_panel = Panel(
        usage,
        title=Text("Recursos", style="bold dim"),
        title_align="left",
        border_style="bright_black",
        box=box.ROUNDED,
        padding=(0, 1),
    )

    sensors = Table(box=None, show_header=False, expand=True, padding=(0, 1), pad_edge=False)
    sensors.add_column("Seccion", style="bold", width=8, no_wrap=True)
    sensors.add_column("Detalle", ratio=1)

    if d["temps"].get("available"):
        t_text = Text()
        for i, (chip, temp) in enumerate(d["temps"]["sensors"].items()):
            if i:
                t_text.append("   ")
            t_text.append(f"{chip} ", style="dim")
            t_text.append(f"{temp:.0f}C", style=_temp_color(temp))
        sensors.add_row("Temps", t_text)
    else:
        sensors.add_row("Temps", Text("n/a", style="dim"))

    if d["gpu"].get("available"):
        for idx, g in enumerate(d["gpu"]["gpus"]):
            sensors.add_row("GPU" if idx == 0 else "", _gpu_line(Text, g))
    else:
        sensors.add_row("GPU", Text("n/a", style="dim"))

    sensors_panel = Panel(
        sensors,
        title=Text("Sensores y GPU", style="bold dim"),
        title_align="left",
        border_style="bright_black",
        box=box.ROUNDED,
        padding=(0, 1),
    )

    return Group(header_panel, usage_panel, sensors_panel)


def _make_console(r, file=None):
    target = sys.stdout if file is None else file
    console = r["Console"](file=target, force_terminal=True, no_color=False)
    if console.color_system is None:
        console = r["Console"](
            file=target, force_terminal=True, color_system="standard", no_color=False
        )
    return console


def _silence_stdout():
    """Tras una tuberia rota, evita el error al vaciar stdout al salir."""
    with contextlib.suppress(Exception):
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())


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


def watch_rich(interval, build_renderable, console, sleep=time.sleep, max_iter=None, live_cls=None):
    """Refresca la vista Rich en su lugar mediante rich.live.Live."""
    if live_cls is None:
        r = _import_rich()
        live_cls = r["Live"]
    n = 0
    try:
        with live_cls(
            build_renderable(),
            console=console,
            auto_refresh=False,
            screen=False,
        ) as live:
            while max_iter is None or n < max_iter:
                if n > 0:
                    live.update(build_renderable(), refresh=True)
                else:
                    live.refresh()
                n += 1
                sleep(interval)
    except KeyboardInterrupt:
        console.print()
    except BrokenPipeError:
        _silence_stdout()
    return 0


MAX_WATCH = 86400  # un dia
MIN_COLUMNS = 50  # por debajo, los paneles cortan los porcentajes


def main(argv=None):
    try:
        return _main(argv)
    except KeyboardInterrupt:
        return 130
    except OSError as e:  # p. ej. disco lleno al redirigir la salida
        _silence_stdout()
        print(f"monitor-pc: no se pudo escribir la salida: {e.strerror}", file=sys.stderr)
        return 1


def _main(argv=None):
    ap = argparse.ArgumentParser(description="Mini monitor del PC")
    ap.add_argument("--json", action="store_true", help="salida JSON")
    ap.add_argument("--watch", type=float, metavar="N", help="refrescar cada N segundos")
    ap.add_argument(
        "--no-color", action="store_true", help="desactivar color y formato enriquecido"
    )
    args = ap.parse_args(argv)
    if args.watch is not None and not 0 < args.watch <= MAX_WATCH:  # NaN tampoco lo cumple
        ap.error(f"--watch debe ser un numero mayor que 0 y como mucho {MAX_WATCH} (un dia)")
    try:
        _ps()
    except ImportError:
        print("monitor-pc: falta psutil (pip install psutil)", file=sys.stderr)
        return 1

    tty = sys.stdout.isatty()
    color = tty and not os.environ.get("NO_COLOR") and not args.no_color and not args.json
    color = color and os.environ.get("TERM") != "dumb"
    roomy = shutil.get_terminal_size().columns >= MIN_COLUMNS
    rich_mods = _import_rich() if color and roomy else None
    with contextlib.suppress(Exception):
        _ps().cpu_percent(interval=None)  # cebar: la primera llamada devuelve 0.0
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
        if rich_mods is not None:
            console = _make_console(rich_mods)
            if args.watch is None:
                console.print(build_rich_view(collect_all(), collect_sysinfo(), rich_mods))
                return 0
            return watch_rich(
                args.watch,
                lambda: build_rich_view(collect_all(), collect_sysinfo(), rich_mods),
                console,
                live_cls=rich_mods["Live"],
            )
        if args.watch is None:
            render()
            return 0
        return watch(args.watch, render)
    except BrokenPipeError:
        _silence_stdout()
        return 0


if __name__ == "__main__":
    sys.exit(main())
