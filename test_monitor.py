import json
import subprocess
from types import SimpleNamespace as NS

import pytest

import monitor as m


class FakePs:
    def cpu_percent(self, interval=None): return 42.5
    def cpu_count(self): return 8
    def virtual_memory(self): return NS(total=16 * 1024**3, used=4 * 1024**3, percent=25.0)
    def disk_usage(self, p): return NS(total=100, used=50, percent=50.0)
    def sensors_battery(self): return NS(percent=50.0, power_plugged=False, secsleft=600)
    def sensors_temperatures(self):
        return {"coretemp": [NS(current=40), NS(current=55), NS(current=47)], "empty": []}


def test_cpu_ok():
    r = m.collect_cpu(FakePs())
    assert r["available"] and r["percent"] == 42.5


def test_battery_none_and_missing():
    f = FakePs(); f.sensors_battery = lambda: None
    assert m.collect_battery(f) == {"available": False}
    class NoBat: pass
    assert m.collect_battery(NoBat())["available"] is False


def test_temps_max_per_chip():
    r = m.collect_temps(FakePs())
    assert r["sensors"] == {"coretemp": 55}
    f = FakePs(); f.sensors_temperatures = lambda: {}
    assert m.collect_temps(f)["available"] is False


def test_collector_exception_contained():
    f = FakePs()
    def boom(p): raise OSError("x")
    f.disk_usage = boom
    r = m.collect_disk(f)
    assert r["available"] is False and "error" in r


def good_run(*a, **k):
    return NS(returncode=0, stdout="RTX 4060, 30, 1000, 8000, 55\n")


def timeout_run(*a, **k): raise subprocess.TimeoutExpired("nvidia-smi", 3)
def rc1_run(*a, **k): return NS(returncode=1, stdout="")
def garbage_run(*a, **k): return NS(returncode=0, stdout="basura")


def test_gpu_absent():
    assert m.collect_gpu(run=good_run, which=lambda _: None)["available"] is False


@pytest.mark.parametrize("run", [timeout_run, rc1_run, garbage_run])
def test_gpu_failures(run):
    assert m.collect_gpu(run=run, which=lambda _: "/bin/x")["available"] is False


def test_gpu_good():
    r = m.collect_gpu(run=good_run, which=lambda _: "/bin/x")
    assert r["gpus"][0]["name"] == "RTX 4060" and r["gpus"][0]["util"] == 30.0


_real_collect_all = m.collect_all


def _data():
    return _real_collect_all(FakePs(), which=lambda _: None)


def test_render_color_toggle():
    d = _data()
    assert "\033[" not in m.render_table(d, color=False)
    d["cpu"]["percent"] = 90.0
    assert "\033[31m90.0%" in m.render_table(d, color=True)
    assert "n/a" in m.render_table(d, color=False)  # GPU ausente


def test_main_json(monkeypatch, capsys):
    monkeypatch.setattr(m, "collect_all", _data)
    assert m.main(["--json"]) == 0
    out = capsys.readouterr().out
    assert "\033[" not in out
    assert {"cpu", "memory", "disk", "battery", "temps", "gpu"} <= set(json.loads(out))


def test_watch_stops_on_keyboard_interrupt():
    calls = {"r": 0, "s": 0}
    def sleep(_):
        calls["s"] += 1
        if calls["s"] == 2:
            raise KeyboardInterrupt
    def render(): calls["r"] += 1
    assert m.watch(1, render, sleep=sleep) == 0
    assert calls["r"] == 2


def test_gpu_na_values_keep_all_gpus():
    out = "A, 30, 1000, 8000, [N/A]\nB, 10, 500, 8000, 40\n"
    r = m.collect_gpu(run=lambda *a, **k: NS(returncode=0, stdout=out), which=lambda _: "/x")
    assert len(r["gpus"]) == 2 and r["gpus"][0]["temp"] is None
    d = _data(); d["gpu"] = r
    assert "n/a" in m.render_table(d)


@pytest.mark.parametrize("v", ["nan", "inf", "0", "-1"])
def test_watch_invalid_values(v):
    with pytest.raises(SystemExit):
        m.main(["--watch", v])


def test_no_color_empty_does_not_disable(monkeypatch, capsys):
    monkeypatch.setenv("NO_COLOR", "")
    monkeypatch.setattr(m.sys.stdout, "isatty", lambda: True, raising=False)
    monkeypatch.setattr(m, "collect_all", _data)
    m.main([])
    assert "\033[" in capsys.readouterr().out
