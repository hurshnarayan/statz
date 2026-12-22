"""Read hardware identity once using native OS tools, without administrator access."""
import json
import platform
import re
import shutil
import subprocess
from pathlib import Path


def command(*args, timeout=6):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout,
                              check=True).stdout.strip()
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return ""


def cpu_model(system):
    try:
        if system == "Darwin":
            return command("/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string") or None
        if system == "Windows":
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                                r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
        for line in Path("/proc/cpuinfo").read_text().splitlines():
            key, _, value = line.partition(":")
            if key.strip() in ("model name", "Hardware") and value.strip():
                return value.strip()
    except (OSError, ValueError):
        pass
    return None


def entries(value):
    """Walk nested native JSON reports, including Apple Silicon memory reports."""
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from entries(child)
    elif isinstance(value, list):
        for child in value:
            yield from entries(child)


def mac_memory(report):
    if not isinstance(report, dict):
        return []
    return [{"name": " ".join(str(item.get(key) or "").strip()
                              for key in ("dimm_manufacturer", "dimm_part_number")).strip(),
             "type": str(item.get("dimm_type") or "").strip(),
             "speed": str(item.get("dimm_speed") or "").strip()}
            for item in entries(report.get("SPMemoryDataType", []))
            if any(item.get(key) for key in ("dimm_manufacturer", "dimm_part_number", "dimm_type", "dimm_speed"))]


def mac_memory_speeds():
    # Older Macs can expose actual module ratings here even when System
    # Information omits them. Apple Silicon often supplies no such property.
    tree = command('/usr/sbin/ioreg', '-p', 'IODeviceTree', '-r', '-n', 'memory', '-l')
    field = re.search(r'"dimm-speeds"\s*=\s*<([^\n]*)>', tree)
    if not field:
        return []
    return [value for value in re.findall(r'"([^"\n]+)"', field[1])
            if re.fullmatch(r'\s*\d+(?:\.\d+)?\s*(?:MHz|MT/s|GHz)\s*', value, re.I)]


def memory_modules(system):
    try:
        if system == "Darwin":
            report = json.loads(command("/usr/sbin/system_profiler", "SPMemoryDataType", "-json"))
            return mac_memory(report)
        if system == "Windows":
            report = json.loads(command("powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                "Get-CimInstance Win32_PhysicalMemory | Select-Object Manufacturer, PartNumber, "
                "ConfiguredClockSpeed, SMBIOSMemoryType | ConvertTo-Json -Compress"))
            types = {20: "DDR", 21: "DDR2", 24: "DDR3", 26: "DDR4", 30: "LPDDR4",
                     34: "DDR5", 35: "LPDDR5"}
            return [{"name": " ".join(str(item.get(key) or "").strip()
                                      for key in ("Manufacturer", "PartNumber")).strip(),
                     "type": types.get(item.get("SMBIOSMemoryType"), ""),
                     "speed": f"{item['ConfiguredClockSpeed']} MHz (reported)"
                              if item.get("ConfiguredClockSpeed") else ""}
                    for item in (report if isinstance(report, list) else [report])
                    if isinstance(item, dict)]
        if shutil.which("lshw"):
            report = json.loads(command("lshw", "-json", "-class", "memory"))
            return [{"name": " ".join(str(item.get(key) or "").strip()
                                      for key in ("vendor", "product")).strip(),
                     "type": str(item.get("description", "")).strip(),
                     "speed": f"{item['clock'] / 1_000_000:g} MHz (reported)"
                              if isinstance(item.get("clock"), (int, float)) and item["clock"] > 0 else ""}
                    for item in entries(report)
                    if str(item.get("id", "")).startswith("bank") and item.get("size")]
    except (ValueError, TypeError, KeyError):
        pass
    return []


def inspect_hardware():
    system = platform.system()
    clock = None
    if system == "Darwin":
        # System Information exposes Apple Silicon identity even when the older
        # Intel-oriented sysctl CPU keys are missing. Collect both reports once.
        try:
            report = json.loads(command("/usr/sbin/system_profiler", "SPHardwareDataType",
                                        "SPMemoryDataType", "-json", timeout=20))
            if not isinstance(report, dict):
                report = {}
        except ValueError:
            report = {}
        processors = report.get("SPHardwareDataType") or [{}]
        processor = processors[0] if isinstance(processors, list) and isinstance(processors[0], dict) else {}
        raw = command("/usr/sbin/sysctl", "-n", "hw.cpufrequency")
        if raw.isdigit() and int(raw) > 0:
            clock = round(int(raw) / 1_000_000)
        if not clock:
            speed = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(GHz|MHz)\s*", str(processor.get("current_processor_speed", "")), re.I)
            if speed:
                clock = round(float(speed[1]) * (1000 if speed[2].lower() == "ghz" else 1))
        modules = mac_memory(report)
        if modules and not any(module['speed'] for module in modules):
            speeds = mac_memory_speeds()
            if len(speeds) == len(modules):
                for module, speed in zip(modules, speeds):
                    module['speed'] = speed
        return {"cpu_model": processor.get("chip_type") or processor.get("processor_name") or cpu_model(system),
                "memory": modules, "cpu_clock_mhz": clock,
                "status": "ready", "platform": "macOS", "source": "macOS System Information"}
    return {"cpu_model": cpu_model(system), "memory": memory_modules(system),
            "cpu_clock_mhz": clock, "status": "ready", "platform": system}
