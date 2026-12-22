import json
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import app
import hardware


class HardwareTests(unittest.TestCase):
    def test_mac_memory_type_and_missing_speed(self):
        report = {"SPMemoryDataType": [{"_items": [
            {"dimm_type": "LPDDR5", "dimm_manufacturer": "Apple"}]}]}
        with patch.object(hardware, "command", return_value=json.dumps(report)):
            self.assertEqual(hardware.memory_modules("Darwin"),
                             [{"name": "Apple", "type": "LPDDR5", "speed": ""}])

    def test_windows_single_module_and_multiple_modules(self):
        module = {"Manufacturer": "Micron", "PartNumber": " ABC ",
                  "SMBIOSMemoryType": 34, "ConfiguredClockSpeed": 5600}
        for report in (module, [module, module]):
            with patch.object(hardware, "command", return_value=json.dumps(report)):
                modules = hardware.memory_modules("Windows")
                self.assertEqual(modules[0], {"name": "Micron ABC", "type": "DDR5",
                                             "speed": "5600 MHz (reported)"})
                self.assertEqual(len(modules), 2 if isinstance(report, list) else 1)

    def test_linux_cpu_model_and_optional_memory_tool(self):
        with patch.object(hardware.Path, "read_text", return_value="processor : 0\nmodel name : ARM Cortex-A76\n"):
            self.assertEqual(hardware.cpu_model("Linux"), "ARM Cortex-A76")
        with patch.object(hardware.shutil, "which", return_value=None):
            self.assertEqual(hardware.memory_modules("Linux"), [])
        report = {"children": [{"id": "bank:0", "size": 8192, "clock": 3200000000,
                               "vendor": "Micron", "description": "DDR4"}]}
        with patch.object(hardware.shutil, "which", return_value="/usr/bin/lshw"), \
             patch.object(hardware, "command", return_value=json.dumps(report)):
            self.assertEqual(hardware.memory_modules("Linux")[0]["speed"], "3200 MHz (reported)")

    def test_failed_commands_return_missing_details(self):
        with patch.object(hardware.subprocess, "run", side_effect=subprocess.TimeoutExpired("test", 6)):
            self.assertEqual(hardware.command("test"), "")
        with patch.object(hardware, "command", return_value="not JSON"):
            self.assertEqual(hardware.memory_modules("Darwin"), [])
            self.assertEqual(hardware.memory_modules("Windows"), [])

    @patch("app.platform.system", return_value="Linux")
    def test_cpu_clock_is_reported_only_when_available(self, _system):
        with patch.object(app.psutil, "cpu_freq", return_value=SimpleNamespace(current=2450.4)):
            self.assertEqual(app.cpu_clock(), 2450)
        for value in (None, SimpleNamespace(current=0), SimpleNamespace(current=float("nan"))):
            with patch.object(app.psutil, "cpu_freq", return_value=value):
                self.assertIsNone(app.cpu_clock())
        with patch.object(app.psutil, "cpu_freq", side_effect=OSError("Unavailable")):
            self.assertIsNone(app.cpu_clock())

    def test_mac_native_clock_and_missing_clock(self):
        with patch.object(hardware.platform, "system", return_value="Darwin"), \
             patch.object(hardware, "command", side_effect=lambda *args, **kwargs: "3200000000" if args[-1] == "hw.cpufrequency" else ""), \
             patch.object(hardware, "cpu_model", return_value="Apple processor"), \
             patch.object(hardware, "memory_modules", return_value=[]):
            self.assertEqual(hardware.inspect_hardware()["cpu_clock_mhz"], 3200)
        with patch.object(app.platform, "system", return_value="Darwin"), \
             patch.object(app, "hardware", {"cpu_clock_mhz": None}):
            self.assertIsNone(app.cpu_clock())

    def test_apple_silicon_uses_system_information_when_cpu_sysctl_is_missing(self):
        report = {"SPHardwareDataType": [{"chip_type": "Apple M4 Max"}],
                  "SPMemoryDataType": [{"dimm_manufacturer": "Hynix", "dimm_type": "LPDDR5"}]}
        with patch.object(hardware.platform, "system", return_value="Darwin"), \
             patch.object(hardware, "command", side_effect=lambda *args, **kwargs:
                          json.dumps(report) if args[0].endswith("system_profiler") else "") as native:
            result = hardware.inspect_hardware()
        self.assertEqual(result["cpu_model"], "Apple M4 Max")
        self.assertEqual(result["memory"][0]["name"], "Hynix")
        self.assertEqual(result["memory"][0]["type"], "LPDDR5")
        self.assertEqual(result["memory"][0]["speed"], "")
        self.assertIsNone(result["cpu_clock_mhz"])
        self.assertEqual(result["status"], "ready")
        profiler_calls = [call for call in native.call_args_list if call.args[0].endswith("system_profiler")]
        self.assertEqual(len(profiler_calls), 1)

    def test_intel_mac_clock_from_hardware_report(self):
        report = {"SPHardwareDataType": [{"processor_name": "Intel Core i7", "current_processor_speed": "2.6 GHz"}]}
        with patch.object(hardware.platform, "system", return_value="Darwin"), \
             patch.object(hardware, "command", side_effect=lambda *args, **kwargs:
                          json.dumps(report) if args[0].endswith("system_profiler") else ""):
            result = hardware.inspect_hardware()
        self.assertEqual(result["cpu_clock_mhz"], 2600)
        self.assertEqual(result["cpu_model"], "Intel Core i7")

    def test_failed_detection_finishes_loading_state(self):
        with patch.object(app, "inspect_hardware", side_effect=OSError("Report unavailable")), \
             patch.object(app, "hardware", {"status": "loading"}), patch("builtins.print"):
            app.load_hardware()
            self.assertEqual(app.hardware["status"], "unavailable")
