import contextlib
import io
import json
import os
import subprocess
import sys
import time
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import monitor as m


class FakePs:
    def cpu_percent(self, interval=None):
        return 42.5

    def cpu_count(self):
        return 8

    def virtual_memory(self):
        return NS(total=16 * 1024**3, used=4 * 1024**3, percent=25.0)

    def disk_usage(self, p):
        return NS(total=100, used=50, percent=50.0)

    def sensors_battery(self):
        return NS(percent=50.0, power_plugged=False, secsleft=600)

    def sensors_temperatures(self):
        return {"coretemp": [NS(current=40), NS(current=55), NS(current=47)], "empty": []}


def good_run(*a, **k):
    return NS(returncode=0, stdout="RTX 4060, 30, 1000, 8000, 55\n")


def timeout_run(*a, **k):
    raise subprocess.TimeoutExpired("nvidia-smi", 3)


def rc1_run(*a, **k):
    return NS(returncode=1, stdout="")


def garbage_run(*a, **k):
    return NS(returncode=0, stdout="basura")


_real_collect_all = m.collect_all


def _data():
    return _real_collect_all(FakePs(), which=lambda _: None)


class TestMonitor(unittest.TestCase):
    def test_cpu_ok(self):
        r = m.collect_cpu(FakePs())
        self.assertTrue(r["available"])
        self.assertEqual(r["percent"], 42.5)

    def test_battery_none_and_missing(self):
        f = FakePs()
        f.sensors_battery = lambda: None
        self.assertEqual(m.collect_battery(f), {"available": False})

        class NoBat:
            pass

        self.assertIs(m.collect_battery(NoBat())["available"], False)

    def test_temps_max_per_chip(self):
        r = m.collect_temps(FakePs())
        self.assertEqual(r["sensors"], {"coretemp": 55})
        f = FakePs()
        f.sensors_temperatures = lambda: {}
        self.assertIs(m.collect_temps(f)["available"], False)

    def test_collector_exception_contained(self):
        f = FakePs()

        def boom(p):
            raise OSError("x")

        f.disk_usage = boom
        r = m.collect_disk(f)
        self.assertIs(r["available"], False)
        self.assertIn("error", r)

    def test_gpu_absent(self):
        self.assertIs(m.collect_gpu(run=good_run, which=lambda _: None)["available"], False)

    def test_gpu_failures(self):
        for run in (timeout_run, rc1_run, garbage_run):
            with self.subTest(run=run.__name__):
                self.assertIs(
                    m.collect_gpu(run=run, which=lambda _: "/bin/x")["available"],
                    False,
                )

    def test_gpu_good(self):
        r = m.collect_gpu(run=good_run, which=lambda _: "/bin/x")
        self.assertEqual(r["gpus"][0]["name"], "RTX 4060")
        self.assertEqual(r["gpus"][0]["util"], 30.0)

    def test_render_color_toggle(self):
        d = _data()
        self.assertNotIn("\033[", m.render_table(d, color=False))
        d["cpu"]["percent"] = 90.0
        self.assertIn("\033[31m90.0%", m.render_table(d, color=True))
        self.assertIn("n/a", m.render_table(d, color=False))  # GPU ausente

    def test_main_json(self):
        buf = io.StringIO()
        with patch.object(m, "collect_all", _data), contextlib.redirect_stdout(buf):
            rc = m.main(["--json"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertNotIn("\033[", out)
        self.assertLessEqual(
            {"cpu", "memory", "disk", "battery", "temps", "gpu"},
            set(json.loads(out)),
        )

    def test_watch_stops_on_keyboard_interrupt(self):
        calls = {"r": 0, "s": 0}

        def sleep(_):
            calls["s"] += 1
            if calls["s"] == 2:
                raise KeyboardInterrupt

        def render():
            calls["r"] += 1

        self.assertEqual(m.watch(1, render, sleep=sleep), 0)
        self.assertEqual(calls["r"], 2)

    def test_gpu_na_values_keep_all_gpus(self):
        out = "A, 30, 1000, 8000, [N/A]\nB, 10, 500, 8000, 40\n"
        r = m.collect_gpu(
            run=lambda *a, **k: NS(returncode=0, stdout=out),
            which=lambda _: "/x",
        )
        self.assertEqual(len(r["gpus"]), 2)
        self.assertIsNone(r["gpus"][0]["temp"])
        d = _data()
        d["gpu"] = r
        self.assertIn("n/a", m.render_table(d))

    def test_watch_invalid_values(self):
        for v in ("nan", "inf", "0", "-1"):
            with (
                self.subTest(v=v),
                contextlib.redirect_stderr(io.StringIO()),
                self.assertRaises(SystemExit),
            ):
                m.main(["--watch", v])

    def test_no_color_empty_does_not_disable(self):
        buf = io.StringIO()
        with (
            patch.dict(os.environ, {"NO_COLOR": ""}),
            patch.object(m.sys, "stdout", buf),
            patch.object(buf, "isatty", return_value=True),
            patch.object(m, "collect_all", _data),
        ):
            m.main([])
        self.assertIn("\033[", buf.getvalue())

    def test_collect_sysinfo_and_fmt_uptime(self):
        self.assertEqual(m._fmt_uptime(None), "n/a")
        self.assertEqual(m._fmt_uptime(900), "15m")
        self.assertEqual(m._fmt_uptime(7500), "2h 05m")
        self.assertEqual(m._fmt_uptime(3 * 86400 + 4 * 3600 + 12 * 60), "3d 04h 12m")

        f = FakePs()
        f.boot_time = lambda: time.time() - 3660
        info = m.collect_sysinfo(f)
        self.assertTrue(info["host"])
        self.assertTrue(info["os"])
        self.assertGreaterEqual(info["uptime_secs"], 3600)

        class BrokenBoot:
            def boot_time(self):
                raise RuntimeError("boom")

        self.assertIsNone(m.collect_sysinfo(BrokenBoot())["uptime_secs"])

    def test_main_rich_absent_falls_back_to_plain(self):
        d = _data()
        expected = m.render_table(d, color=True)
        buf = io.StringIO()
        with (
            patch.dict(sys.modules, {"rich": None}),
            patch.dict(os.environ, {"NO_COLOR": ""}),
            patch.object(m.sys, "stdout", buf),
            patch.object(buf, "isatty", return_value=True),
            patch.object(m, "collect_all", return_value=d),
        ):
            rc = m.main([])
        self.assertEqual(rc, 0)
        self.assertEqual(buf.getvalue().strip(), expected)
        self.assertNotIn("Sensores y GPU", buf.getvalue())

    def test_main_plain_on_no_color_and_non_tty(self):
        d = _data()
        expected = m.render_table(d, color=False)
        cases = [
            (["--no-color"], True, {"NO_COLOR": ""}),
            ([], True, {"NO_COLOR": "1"}),
            ([], False, {"NO_COLOR": ""}),
        ]
        for argv, is_tty, env in cases:
            with self.subTest(argv=argv, is_tty=is_tty, env=env):
                buf = io.StringIO()
                with (
                    patch.dict(os.environ, env),
                    patch.object(m.sys, "stdout", buf),
                    patch.object(buf, "isatty", return_value=is_tty),
                    patch.object(m, "collect_all", return_value=d),
                ):
                    rc = m.main(argv)
                self.assertEqual(rc, 0)
                out = buf.getvalue()
                self.assertNotIn("\033[", out)
                self.assertEqual(out.strip(), expected)

    def test_main_json_unchanged_even_on_tty(self):
        d = _data()
        buf = io.StringIO()
        with (
            patch.dict(os.environ, {"NO_COLOR": ""}),
            patch.object(m.sys, "stdout", buf),
            patch.object(buf, "isatty", return_value=True),
            patch.object(m, "collect_all", return_value=d),
        ):
            rc = m.main(["--json"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertNotIn("\033[", out)
        self.assertEqual(json.loads(out), d)

    def test_main_rich_present_tty_renders_panels_and_bars(self):
        r = m._import_rich()
        if r is None:
            self.skipTest("rich no instalado")
        d = _data()
        d["gpu"] = {
            "available": True,
            "gpus": [{"name": "RTX 4060", "util": 30.0, "mem_used": 1000.0,
                      "mem_total": 8000.0, "temp": 55.0}],
        }
        sysinfo = {"host": "pc-prueba", "os": "Linux 6.12", "uptime_secs": 3720}
        buf = io.StringIO()
        with (
            patch.dict(os.environ, {"NO_COLOR": ""}),
            patch.object(m.sys, "stdout", buf),
            patch.object(buf, "isatty", return_value=True),
            patch.object(m, "collect_all", return_value=d),
            patch.object(m, "collect_sysinfo", return_value=sysinfo),
        ):
            rc = m.main([])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("\033[", out)
        for expected in ("monitor-pc", "pc-prueba", "Linux 6.12", "1h 02m",
                         "Recursos", "Sensores y GPU", "RTX 4060", "━"):
            self.assertIn(expected, out)

    def test_rich_thresholds_and_missing_sections(self):
        r = m._import_rich()
        if r is None:
            self.skipTest("rich no instalado")
        self.assertEqual(m._threshold_color(None), "dim")
        self.assertEqual(m._threshold_color(40.0), "green")
        self.assertEqual(m._threshold_color(70.0), "yellow")
        self.assertEqual(m._threshold_color(90.0), "red")
        self.assertEqual(m._threshold_color(80.0, invert=True), "green")
        self.assertEqual(m._threshold_color(30.0, invert=True), "yellow")
        self.assertEqual(m._threshold_color(10.0, invert=True), "red")

        d = _data()
        d["cpu"]["available"] = False
        d["battery"]["percent"] = 15.0
        d["temps"] = {"available": False}
        d["gpu"] = {"available": False}
        buf = io.StringIO()
        console = r["Console"](file=buf, width=82, force_terminal=True, color_system="standard")
        console.print(m.build_rich_view(d, {"host": "h", "os": "Linux", "uptime_secs": None}, r))
        out = buf.getvalue()
        self.assertIn("15.0%", out)
        self.assertIn("n/a", out)

    def test_watch_rich_stops_on_keyboard_interrupt(self):
        r = m._import_rich()
        if r is None:
            self.skipTest("rich no instalado")
        d = _data()
        sysinfo = {"host": "h", "os": "Linux", "uptime_secs": 60}
        buf = io.StringIO()
        console = r["Console"](file=buf, width=82, force_terminal=True, color_system="standard")
        calls = {"b": 0, "s": 0}

        def build():
            calls["b"] += 1
            return m.build_rich_view(d, sysinfo, r)

        def sleep(_):
            calls["s"] += 1
            if calls["s"] == 2:
                raise KeyboardInterrupt

        rc = m.watch_rich(0.5, build, console, sleep=sleep, live_cls=r["Live"])
        self.assertEqual(rc, 0)
        self.assertEqual(calls["b"], 2)
        self.assertIn("Recursos", buf.getvalue())

    def test_main_watch_dispatches_rich_vs_plain(self):
        r = m._import_rich()
        if r is None:
            self.skipTest("rich no instalado")
        buf = io.StringIO()
        with (
            patch.dict(os.environ, {"NO_COLOR": ""}),
            patch.object(m.sys, "stdout", buf),
            patch.object(buf, "isatty", return_value=True),
            patch.object(m, "watch_rich", return_value=0) as wr,
            patch.object(m, "watch", return_value=0) as wp,
        ):
            m.main(["--watch", "1"])
        wr.assert_called_once()
        wp.assert_not_called()

        with (
            patch.dict(os.environ, {"NO_COLOR": "1"}),
            patch.object(m.sys, "stdout", buf),
            patch.object(buf, "isatty", return_value=True),
            patch.object(m, "watch_rich", return_value=0) as wr2,
            patch.object(m, "watch", return_value=0) as wp2,
        ):
            m.main(["--watch", "1"])
        wr2.assert_not_called()
        wp2.assert_called_once()


class TestLecturasRaras(unittest.TestCase):
    """Sensores y controladores que devuelven basura: se pierde ese dato, no el programa."""

    def _ps(self, value):
        ps = FakePs()
        ps.cpu_percent = lambda interval=None: value
        ps.virtual_memory = lambda: NS(total=value, used=value, percent=50.0)
        ps.sensors_battery = lambda: NS(percent=80.0, power_plugged=None, secsleft=value)
        ps.sensors_temperatures = lambda: {"malo": [NS(current=value)],
                                           "bueno": [NS(current=value), NS(current=42.0)]}
        return ps

    def test_none_nan_e_infinito(self):
        for value in (None, float("nan"), float("inf")):
            with self.subTest(value=value):
                d = _real_collect_all(self._ps(value), which=lambda _: None)
                json.dumps(d, allow_nan=False)
                self.assertFalse(d["cpu"]["available"])
                self.assertEqual(d["temps"]["sensors"], {"bueno": 42.0})
                self.assertIn("estado desconocido", m.render_table(d))
                rich = m._import_rich()
                if rich:
                    rich["Console"](file=io.StringIO()).print(m.build_rich_view(d, r=rich))

    def test_bateria_llena_en_verde(self):
        self.assertIn("\033[32m100.0%", m._pct(100.0, True, invert=True))
        self.assertIn("\033[31m5.0%", m._pct(5.0, True, invert=True))
        self.assertIn("\033[31m95.0%", m._pct(95.0, True))

    def test_gpu_comas_avisos_y_lineas_vacias(self):
        out = ('"NVIDIA, RTX 4060", 30, 1000, 8000, 55\n\nWARNING: thermal\n'
               'RTX\x1b[31m 4070, nan, 5, 9, 40\n')
        d = m.collect_gpu(run=lambda *a, **k: NS(returncode=0, stdout=out), which=lambda _: "x")
        names = [g["name"] for g in d["gpus"]]
        self.assertEqual(names, ["NVIDIA, RTX 4060", "RTX[31m 4070"])
        self.assertEqual([g["temp"] for g in d["gpus"]], [55.0, 40.0])
        self.assertIsNone(d["gpus"][1]["util"])

    def test_ctrl_c_al_arrancar_y_salida_que_falla(self):
        err = io.StringIO()
        with patch.object(m.time, "sleep", side_effect=KeyboardInterrupt):
            self.assertEqual(m.main([]), 130)
        with patch.object(m, "collect_all", side_effect=OSError(28, "disco lleno")), \
                patch.object(m, "_silence_stdout"), contextlib.redirect_stderr(err):
            self.assertEqual(m.main(["--json"]), 1)
        self.assertIn("disco lleno", err.getvalue())

    def test_watch_enorme_y_sin_psutil(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            with self.assertRaises(SystemExit):
                m.main(["--watch", "1e20"])
            with patch.object(m, "_ps", side_effect=ImportError):
                self.assertEqual(m.main([]), 1)
        self.assertIn("falta psutil", err.getvalue())


if __name__ == "__main__":
    unittest.main()
