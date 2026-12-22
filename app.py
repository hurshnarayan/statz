"""A local, one-second system monitor. Run with: python app.py."""
import json
import errno
import math
import os
import platform
import socket
import signal
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import psutil
from hardware import inspect_hardware
from clocks import live_clocks, read_stream
from mac_temperature import read_temperature as mac_temperature

ROOT = Path(__file__).resolve().parent
snapshot = None
lock = threading.Lock()
internet = None
hardware = {"cpu_model": None, "memory": [], "status": "loading"}


def load_hardware():
    global hardware
    try:
        hardware = inspect_hardware()
    except (OSError, ValueError, TypeError) as error:
        print("Hardware detection failed:", error, flush=True)
        hardware = {"cpu_model": None, "memory": [], "status": "unavailable"}


def cpu_clock():
    if platform.system() == "Darwin":
        # psutil cannot provide a reliable live clock on Apple Silicon.
        return hardware.get("cpu_clock_mhz")
    try:
        frequency = psutil.cpu_freq()
        if frequency and frequency.current > 0 and math.isfinite(frequency.current):
            return round(frequency.current)
    except (OSError, NotImplementedError, RuntimeError, psutil.Error):
        pass
    return None


def temperature(cpu):
    """Prefer CPU sensors; never label a fallback as a real measurement."""
    if platform.system() == 'Darwin':
        native = mac_temperature()
        if native:
            return native
    sensors = getattr(psutil, "sensors_temperatures", lambda: {})()
    for name in ("cpu_thermal", "coretemp", "k10temp", "cpu-thermal"):
        for sensor in sensors.get(name, []):
            if sensor.current is not None and math.isfinite(sensor.current):
                return {"value": sensor.current, "simulated": False, "source": name}
    for name, entries in sensors.items():
        for sensor in entries:
            if sensor.current is not None and math.isfinite(sensor.current):
                return {"value": sensor.current, "simulated": False, "source": name}
    return {"value": round(39 + cpu * 0.16 + 2 * math.sin(time.monotonic() / 12), 1),
            "simulated": True, "source": "No readable sensor"}


def check_internet():
    """A TCP reachability check, not a bandwidth test. Never block sampling."""
    global internet
    while True:
        connected = False
        for address in ("1.1.1.1", "8.8.8.8"):
            try:
                with socket.create_connection((address, 443), timeout=0.7):
                    connected = True
                break
            except OSError:
                pass
        internet = connected
        time.sleep(5)


def health(cpu, memory, disk, temp, connected):
    issues = []
    if cpu >= 90:
        issues.append("CPU is very busy")
    if memory >= 90:
        issues.append("Memory is nearly full")
    if disk >= 90:
        issues.append("Storage is nearly full")
    if not temp["simulated"] and temp["value"] >= 80:
        issues.append("Temperature is high")
    if connected is False:
        issues.append("Internet check failed")
    return {"ok": not issues, "message": "; ".join(issues) if issues else "Everything looks good"}


def storage_path():
    data_volume = Path('/System/Volumes/Data')
    if platform.system() == 'Darwin' and data_volume.exists():
        return str(data_volume)
    return Path.home().anchor


def sample_forever():
    global snapshot
    previous_net = psutil.net_io_counters()
    previous_time = time.monotonic()
    psutil.cpu_percent(percpu=True)
    while True:
        started = time.monotonic()
        try:
            cores = psutil.cpu_percent(percpu=True)
            cpu = round(sum(cores) / len(cores), 1) if cores else 0
            memory = psutil.virtual_memory()
            disk_path = storage_path()
            disk = psutil.disk_usage(disk_path)
            try:
                temp = temperature(cpu)
            except (OSError, RuntimeError):
                temp = {"value": round(39 + cpu * 0.16, 1), "simulated": True,
                        "source": "Sensor unavailable"}
            net = psutil.net_io_counters()
            now = time.monotonic()
            elapsed = max(now - previous_time, 0.001)
            network = {"download": max(0, net.bytes_recv - previous_net.bytes_recv) / elapsed,
                       "upload": max(0, net.bytes_sent - previous_net.bytes_sent) / elapsed,
                       "connected": internet}
            previous_net, previous_time = net, now
            data = {"timestamp": time.time(), "hardware": hardware,
                    "cpu": {"percent": cpu, "cores": cores, "clock_mhz": cpu_clock(),
                            "clock_clusters": live_clocks()},
                    "memory": {"used": memory.total - memory.available, "total": memory.total,
                               "percent": memory.percent},
                    "disk": {"used": disk.used, "total": disk.total, "free": disk.free, "percent": disk.percent,
                             "path": disk_path}, "temperature": temp, "network": network,
                    "health": health(cpu, memory.percent, disk.percent, temp, internet)}
            with lock:
                snapshot = data
        except (OSError, psutil.Error) as error:
            print("Sample failed:", error, flush=True)
        time.sleep(max(0, 1 - (time.monotonic() - started)))


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/metrics":
            with lock:
                data = snapshot
            body = json.dumps(data).encode()
            content_type = "application/json"
            status = 200 if data else 503
        elif path in ("/", "/style.css", "/dashboard.js", "/icons.svg"):
            filename = "index.html" if path == "/" else path[1:]
            body = (ROOT / "static" / filename).read_bytes()
            content_type = {"index.html": "text/html; charset=utf-8",
                            "style.css": "text/css", "dashboard.js": "text/javascript",
                            "icons.svg": "image/svg+xml"}[filename]
            status = 200
        else:
            self.send_error(404)
            return
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_):
        pass


def create_server():
    try:
        port = int(os.environ.get('PORT', '8000'))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        print('PORT must be a number from 1 to 65535.', file=sys.stderr)
        raise SystemExit(1) from None
    try:
        return ThreadingHTTPServer(('127.0.0.1', port), Handler)
    except OSError as error:
        if error.errno in (errno.EADDRINUSE, 10048):
            print(f'Port {port} is already in use. Another dashboard may still be running.\n'
                  'Stop it with Ctrl+C in its terminal, then start again.\n'
                  'To use another port on macOS or Linux: PORT=8001 just dev', file=sys.stderr)
        else:
            print(f'Cannot start the dashboard on port {port}: {error}', file=sys.stderr)
        raise SystemExit(1) from None


def main():
    # Bind before starting workers so a busy port cannot leave a reader running.
    server = create_server()
    clock_stop = threading.Event()
    clock_reader = None
    stopping = False

    def request_stop(_signal, _frame):
        nonlocal stopping
        if not stopping:
            stopping = True
            raise KeyboardInterrupt

    try:
        # The terminal and launcher can both deliver the same interrupt. Only
        # the first starts shutdown; later signals must not interrupt cleanup.
        signal.signal(signal.SIGINT, request_stop)
        signal.signal(signal.SIGTERM, request_stop)
        if os.environ.get('STATZ_CLOCK_STREAM') == '1' and platform.system() == 'Darwin':
            clock_reader = threading.Thread(target=read_stream, args=(sys.stdin.buffer, clock_stop))
            clock_reader.start()
        threading.Thread(target=load_hardware, daemon=True).start()
        threading.Thread(target=check_internet, daemon=True).start()
        threading.Thread(target=sample_forever, daemon=True).start()
        print(f'Dashboard: http://127.0.0.1:{server.server_address[1]}  (Ctrl+C to stop)', flush=True)
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stopping = True
        clock_stop.set()
        server.server_close()
        if clock_reader is not None:
            clock_reader.join()


if __name__ == '__main__':
    main()
