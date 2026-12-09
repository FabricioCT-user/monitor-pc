import contextlib
import io
import json
import os
import subprocess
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


if __name__ == "__main__":
    unittest.main()
