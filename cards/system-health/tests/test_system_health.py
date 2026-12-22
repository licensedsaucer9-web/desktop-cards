"""The system health producer, on made-up sensors: the real card, sysfs and /proc are never read."""
import os
import subprocess
import tempfile
import time
import unittest
import warnings
from pathlib import Path
from unittest import mock

from system_health import cli, config, sensors

GPU = {"temp": 40.16, "fan": 38, "power": 21.8, "power_limit": 220, "vram_used": 1807, "vram_total": 8192}
MEMORY = {"total": 16 * 1024 ** 2, "available": 8 * 1024 ** 2, "swap_total": 8 * 1024 ** 2, "swap_free": 8 * 1024 ** 2}


class TempDir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def patch(self, target, name, value):
        patcher = mock.patch.object(target, name, value)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, name, text):
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path


class ParseGpu(unittest.TestCase):
    def test_numbers(self):
        self.assertEqual(sensors.parse_gpu("40.16, 38, 21.82, 220.00, 1807, 8192\n"),
                         {"temp": 40.16, "fan": 38, "power": 21.82, "power_limit": 220,
                          "vram_used": 1807, "vram_total": 8192})

    def test_unsupported_fields_are_unknown_and_the_rest_stays(self):
        gpu = sensors.parse_gpu("51, [N/A], [Not Supported], [N/A], 1807, 8192")
        self.assertEqual((gpu["temp"], gpu["fan"], gpu["power"], gpu["power_limit"]), (51, None, None, None))

    def test_first_of_several_cards(self):
        self.assertEqual(sensors.parse_gpu("40, 1, 2, 3, 4, 5\n90, 1, 2, 3, 4, 5")["temp"], 40)

    def test_a_card_off_the_bus(self):
        for output, code in (("Unable to determine the device handle for GPU0: Unknown Error", 255),
                             ("No devices were found", 6),
                             (", ".join(["[GPU is lost]"] * 6), 0)):
            with self.subTest(output=output):
                self.assertEqual(sensors.parse_gpu(output, code), {"error": sensors.NOT_RESPONDING})

    def test_other_failures_are_not_called_a_dead_card(self):
        mismatch = "Failed to initialize NVML: Driver/library version mismatch"
        self.assertEqual(sensors.parse_gpu(mismatch, 18), {"error": sensors.DRIVER_MISMATCH})
        self.assertEqual(sensors.parse_gpu("", 1), {"error": sensors.SMI_FAILED})
        self.assertEqual(sensors.parse_gpu("", 0), {"error": sensors.SMI_FAILED})


class ReadGpu(TempDir):
    def smi(self, script):
        path = self.write("bin/nvidia-smi", "#!/bin/sh\n" + script)
        path.chmod(0o755)
        self.patch(sensors.shutil, "which", lambda name: str(path))
        env = mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)

    def test_not_installed(self):
        self.patch(sensors.shutil, "which", lambda name: None)
        self.assertIsNone(sensors.read_gpu())

    def test_answers(self):
        self.smi("echo '40, 38, 21.8, 220, 1807, 8192'")
        self.assertEqual(sensors.read_gpu()["vram_total"], 8192)

    def test_a_hang_is_given_up_without_waiting_for_the_process(self):
        self.smi("exec sleep 5")
        waited = mock.Mock(side_effect=AssertionError("must not wait for a stuck process"))
        started = time.monotonic()
        with mock.patch.object(subprocess.Popen, "wait", waited), warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)  # "still running": that is the point
            self.assertEqual(sensors.read_gpu(timeout=0.1), {"error": sensors.NOT_RESPONDING})
        self.assertLess(time.monotonic() - started, 2)
        self.assertTrue((self.tmp / "desktop-cards-nvidia-smi.pid").read_text().isdigit())

    def test_no_new_process_while_the_stuck_one_lingers(self):
        self.smi("echo '40, 38, 21.8, 220, 1807, 8192'")
        self.write("desktop-cards-nvidia-smi.pid", "77")
        self.patch(sensors, "PROC", self.tmp / "proc")
        self.write("proc/77/comm", "nvidia-smi\n")
        with mock.patch.object(sensors.subprocess, "Popen") as popen:
            self.assertEqual(sensors.read_gpu(), {"error": sensors.NOT_RESPONDING})
        popen.assert_not_called()

        self.write("proc/77/comm", "bash\n")  # the number was reused by something else
        self.assertEqual(sensors.read_gpu()["temp"], 40)


class ReadSysfs(TempDir):
    def setUp(self):
        super().setUp()
        self.patch(sensors, "HWMON", self.tmp / "hwmon")
        self.patch(sensors, "THERMAL", self.tmp / "thermal")
        self.patch(sensors, "MEMINFO", self.tmp / "meminfo")

    def sensor(self, chip, name, number, label, value):
        self.write(f"hwmon/{chip}/name", name + "\n")
        self.write(f"hwmon/{chip}/temp{number}_label", label + "\n")
        self.write(f"hwmon/{chip}/temp{number}_input", value + "\n")

    def test_found_by_name_whatever_the_number(self):
        self.sensor("hwmon7", "coretemp", 1, "Package id 0", "72000")
        self.sensor("hwmon7", "coretemp", 2, "Core 0", "99000")
        self.sensor("hwmon2", "nvme", 1, "Composite", "36850")
        self.sensor("hwmon3", "nvme", 1, "Composite", "41850")
        self.sensor("hwmon3", "nvme", 3, "Sensor 2", "88000")
        self.assertEqual(sensors.read_cpu_temp(), 72)
        self.assertEqual(sensors.read_nvme_temp(), 41.85)

    def test_amd(self):
        self.sensor("hwmon0", "k10temp", 1, "Tctl", "50125")
        self.assertEqual(sensors.read_cpu_temp(), 50.125)

    def test_thermal_zone_when_there_is_no_cpu_chip(self):
        self.write("thermal/thermal_zone0/type", "acpitz\n")
        self.write("thermal/thermal_zone0/temp", "27800\n")
        self.write("thermal/thermal_zone3/type", "x86_pkg_temp\n")
        self.write("thermal/thermal_zone3/temp", "61000\n")
        self.assertEqual(sensors.read_cpu_temp(), 61)

    def test_nothing_there(self):
        self.assertIsNone(sensors.read_cpu_temp())
        self.assertIsNone(sensors.read_nvme_temp())
        self.assertEqual(set(sensors.read_memory().values()), {None})

    def test_unreadable_input(self):
        self.sensor("hwmon2", "nvme", 1, "Composite", "")
        self.assertIsNone(sensors.read_nvme_temp())

    def test_memory(self):
        self.write("meminfo", "MemTotal:  1000 kB\nMemFree:  10 kB\nMemAvailable:  600 kB\n"
                              "SwapTotal:  50 kB\nSwapFree:  20 kB\nHugePages_Total:  0\n")
        self.assertEqual(sensors.read_memory(),
                         {"total": 1000, "available": 600, "swap_total": 50, "swap_free": 20})


class Config(TempDir):
    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.tmp)})
        env.start()
        self.addCleanup(env.stop)

    def load(self, text):
        self.write("desktop-cards/system-health.json", text)
        return config.load()

    def test_no_file(self):
        self.assertEqual(config.load(), (config.DEFAULTS, ""))

    def test_single_values_override_and_null_switches_off(self):
        limits, error = self.load('{"gpu_temp": {"warn": 70}, "ram": {"critical": null}}')
        self.assertEqual(limits["gpu_temp"], {"warn": 70, "critical": 90})
        self.assertEqual(limits["ram"], {"warn": 85, "critical": None})
        self.assertEqual(error, "")
        self.assertEqual(config.DEFAULTS["gpu_temp"]["warn"], 80, "the defaults themselves are left alone")

    def test_bad_values_keep_the_default_and_are_named(self):
        limits, error = self.load('{"gpu_temp": {"warn": "hot", "critical": 85}, "cpu": {}, "ram": 5, '
                                  '"swap": {"warn": NaN, "max": 1}}')
        self.assertEqual(limits["gpu_temp"], {"warn": 80, "critical": 85})
        self.assertEqual({key: limits[key] for key in ("ram", "swap")},
                         {key: config.DEFAULTS[key] for key in ("ram", "swap")})
        self.assertEqual(error, "system-health.json: ignored gpu_temp.warn, cpu, ram, swap.warn, swap.max")

    def test_broken_file(self):
        for text in ("{", "[]"):
            with self.subTest(text=text):
                limits, error = self.load(text)
                self.assertEqual(limits, config.DEFAULTS)
                self.assertIn("using the defaults", error)

    def test_level_is_above_not_at_the_threshold(self):
        steps = {"warn": 80, "critical": 90}
        self.assertEqual([config.level(value, steps) for value in (None, 0, 80, 80.1, 90, 91)],
                         ["ok", "ok", "ok", "warn", "warn", "critical"])


class Rows(unittest.TestCase):
    def rows(self, gpu=GPU, cpu=50, nvme=37, **memory):
        with mock.patch.object(sensors, "read_gpu", return_value=gpu), \
                mock.patch.object(sensors, "read_cpu_temp", return_value=cpu), \
                mock.patch.object(sensors, "read_nvme_temp", return_value=nvme), \
                mock.patch.object(sensors, "read_memory", return_value=MEMORY | memory), \
                mock.patch.object(config, "load", return_value=(config.DEFAULTS, "")):
            return {row["key"]: row for row in cli.get_health()["rows"]}

    def test_normal(self):
        rows = self.rows()
        self.assertEqual([(row["label"], row["value"], row["note"]) for row in rows.values()], [
            ("GPU", "40 °C", "fan 38%"), ("GPU power", "22 / 220 W", ""), ("VRAM", "1.8 / 8.0 GiB", ""),
            ("CPU", "50 °C", ""), ("NVMe", "37 °C", ""),
            ("RAM", "8.0 / 16.0 GiB", "8.0 GiB free"), ("Swap", "0.0 / 8.0 GiB", "")])
        self.assertEqual({row["level"] for row in rows.values()}, {"ok"})
        self.assertEqual(rows["vram"]["percent"], 22.1)

    def test_warnings_from_the_issue(self):
        rows = self.rows(gpu=GPU | {"temp": 81, "power": 215}, available=int(0.14 * MEMORY["total"]))
        self.assertEqual([rows[key]["level"] for key in ("gpu_temp", "gpu_power", "ram")], ["warn"] * 3)
        self.assertEqual(rows["ram"]["note"], "⚠ low: 2.2 GiB free")
        self.assertEqual(rows["cpu_temp"]["level"], "ok")

    def test_a_stopped_fan_is_shown_and_an_unknown_one_is_not(self):
        self.assertEqual(self.rows(gpu=GPU | {"fan": 0})["gpu_temp"]["note"], "fan 0%")
        self.assertEqual(self.rows(gpu=GPU | {"fan": None})["gpu_temp"]["note"], "")

    def test_unknown_power_limit(self):
        row = self.rows(gpu=GPU | {"power_limit": None})["gpu_power"]
        self.assertEqual((row["value"], row["percent"], row["level"]), ("22 W", None, "ok"))

    def test_a_dead_card_warns_and_keeps_every_row(self):
        rows = self.rows(gpu={"error": sensors.NOT_RESPONDING})
        self.assertEqual(list(rows), list(self.rows()))
        self.assertEqual((rows["gpu_temp"]["level"], rows["gpu_temp"]["note"]), ("critical", "⚠ not responding"))

    def test_no_nvidia_card(self):
        self.assertEqual(list(self.rows(gpu=None)), ["cpu_temp", "nvme_temp", "ram", "swap"])

    def test_nothing_readable(self):
        rows = self.rows(gpu=dict.fromkeys(GPU), cpu=None, nvme=None, **dict.fromkeys(MEMORY))
        self.assertEqual({(row["value"], row["percent"], row["level"]) for row in rows.values()}, {("—", None, "ok")})

    def test_no_swap(self):
        self.assertEqual(self.rows(swap_total=0, swap_free=0)["swap"]["value"], "off")


if __name__ == "__main__":
    unittest.main()
