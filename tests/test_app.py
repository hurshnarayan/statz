import io
import errno
import json
import os
import subprocess
import sys
import textwrap
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import app


class DashboardTests(unittest.TestCase):
    def test_busy_port_exits_before_starting_workers(self):
        error = io.StringIO()
        with patch.dict(app.os.environ, {'PORT': '8000', 'STATZ_CLOCK_STREAM': '1'}), \
             patch.object(app, 'ThreadingHTTPServer', side_effect=OSError(errno.EADDRINUSE, 'Address already in use')), \
             patch.object(app.threading, 'Thread') as worker, patch.object(app.sys, 'stderr', error):
            with self.assertRaises(SystemExit) as result:
                app.main()
        self.assertEqual(result.exception.code, 1)
        worker.assert_not_called()
        self.assertIn('Port 8000 is already in use', error.getvalue())
        self.assertIn('Ctrl+C', error.getvalue())

    def test_invalid_port_is_rejected(self):
        with patch.dict(app.os.environ, {'PORT': 'wrong'}), \
             patch.object(app, 'ThreadingHTTPServer') as server, patch.object(app.sys, 'stderr', io.StringIO()):
            with self.assertRaises(SystemExit):
                app.create_server()
        server.assert_not_called()

    def test_normal_shutdown_stops_and_joins_clock_reader(self):
        server = Mock(server_address=('127.0.0.1', 8000))
        server.serve_forever.side_effect = KeyboardInterrupt
        reader = Mock()
        with patch.dict(app.os.environ, {'STATZ_CLOCK_STREAM': '1'}), \
             patch.object(app.platform, 'system', return_value='Darwin'), \
             patch.object(app, 'create_server', return_value=server), \
             patch.object(app.signal, 'signal'), \
             patch.object(app.threading, 'Thread', side_effect=[reader, Mock(), Mock(), Mock()]) as threads, \
             patch('builtins.print'):
            app.main()
        stop = threads.call_args_list[0].kwargs['args'][1]
        self.assertTrue(stop.is_set())
        reader.join.assert_called_once()
        server.server_close.assert_called_once()

    @unittest.skipUnless(os.name == 'posix', 'Unix signal regression check')
    def test_repeated_interrupts_during_cleanup_exit_without_traceback(self):
        script = textwrap.dedent('''
            import os, signal
            from types import SimpleNamespace
            from unittest.mock import patch
            import app

            class Server:
                server_address = ('127.0.0.1', 8000)
                def serve_forever(self):
                    os.kill(os.getpid(), signal.SIGINT)
                def server_close(self):
                    os.kill(os.getpid(), signal.SIGINT)
                    os.kill(os.getpid(), signal.SIGINT)
                    os.kill(os.getpid(), signal.SIGTERM)

            read_fd, write_fd = os.pipe()
            with os.fdopen(read_fd, 'rb', buffering=0) as stream:
                with patch.dict(os.environ, {'STATZ_CLOCK_STREAM': '1'}), \\
                     patch.object(app.platform, 'system', return_value='Darwin'), \\
                     patch.object(app.sys, 'stdin', SimpleNamespace(buffer=stream)), \\
                     patch.object(app, 'create_server', return_value=Server()), \\
                     patch.object(app, 'load_hardware', return_value=None), \\
                     patch.object(app, 'check_internet', return_value=None), \\
                     patch.object(app, 'sample_forever', return_value=None):
                    app.main()
            os.close(write_fd)
            print('Clean shutdown')
        ''')
        result = subprocess.run([sys.executable, '-c', script], capture_output=True,
                                text=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('Clean shutdown', result.stdout)
        self.assertNotIn('Traceback', result.stderr)
        self.assertNotIn('Fatal Python error', result.stderr)

    def test_health_thresholds_and_simulated_heat(self):
        real = {"value": 80, "simulated": False}
        result = app.health(90, 90, 90, real, False)
        for word in ("CPU", "Memory", "Storage", "Temperature", "Internet"):
            self.assertIn(word, result["message"])
        self.assertFalse(result["ok"])
        self.assertTrue(app.health(89, 89, 89, {"value": 100, "simulated": True}, True)["ok"])

    @patch('app.mac_temperature', return_value=None)
    def test_real_cpu_sensor_preferred_and_missing_sensor_disclosed(self, _native):
        sensors = {"other": [SimpleNamespace(current=28)],
                   "cpu_thermal": [SimpleNamespace(current=52)]}
        with patch.object(app.psutil, "sensors_temperatures", return_value=sensors, create=True):
            self.assertEqual(app.temperature(10), {"value": 52, "simulated": False, "source": "cpu_thermal"})
        with patch.object(app.psutil, "sensors_temperatures", return_value={}, create=True):
            self.assertTrue(app.temperature(10)["simulated"])
        with patch.object(app.psutil, "sensors_temperatures", return_value={"bad": [SimpleNamespace(current=float("nan"))]}, create=True):
            self.assertTrue(app.temperature(10)["simulated"])

    def test_linux_samples_cpu_clock_memory_disk_temperature_and_network(self):
        samples = []

        def pause(_):
            samples.append(app.snapshot)
            if len(samples) == 2:
                raise StopIteration

        counters = [SimpleNamespace(bytes_recv=n, bytes_sent=n // 2) for n in (1000, 3048, 7144)]
        with patch.object(app.platform, 'system', return_value='Linux'), \
             patch.object(app.psutil, "cpu_percent", side_effect=[[0, 0], [20, 40], [60, 80]]), \
             patch.object(app.psutil, "virtual_memory", return_value=SimpleNamespace(total=1000, available=400, percent=60)), \
             patch.object(app.psutil, "disk_usage", return_value=SimpleNamespace(used=500, total=2000, free=1500, percent=25)), \
             patch.object(app.psutil, "net_io_counters", side_effect=counters), \
             patch.object(app.psutil, "cpu_freq", side_effect=[SimpleNamespace(current=1200), SimpleNamespace(current=2200)]), \
             patch.object(app.psutil, "sensors_temperatures", return_value={'cpu_thermal': [SimpleNamespace(current=57.5)]}, create=True), \
             patch.object(app, 'mac_temperature', side_effect=AssertionError('macOS reader must not run on Linux')), \
             patch.object(app, "live_clocks", return_value=[]), \
             patch.object(app.time, "monotonic", side_effect=[0, 1, 2, 2, 3, 4, 4]), \
             patch.object(app.time, "sleep", side_effect=pause):
            with self.assertRaises(StopIteration):
                app.sample_forever()
        self.assertEqual([s["cpu"]["percent"] for s in samples], [30, 70])
        self.assertEqual([s["network"]["download"] for s in samples], [1024, 2048])
        self.assertEqual(samples[1]["network"]["upload"], 1024)
        self.assertEqual(samples[1]["memory"]["used"], 600)
        self.assertEqual(samples[1]["disk"]["free"], 1500)
        self.assertEqual([s['cpu']['clock_mhz'] for s in samples], [1200, 2200])
        self.assertEqual(samples[1]['temperature'], {'value': 57.5, 'simulated': False, 'source': 'cpu_thermal'})
        self.assertEqual(samples[1]['disk']['path'], '/')
        self.assertNotIn("processes", samples[1])

    def test_mac_storage_uses_data_volume_and_other_platforms_use_root(self):
        with patch.object(app.platform, 'system', return_value='Darwin'), \
             patch.object(app.Path, 'exists', return_value=True):
            self.assertEqual(app.storage_path(), '/System/Volumes/Data')
        with patch.object(app.platform, 'system', return_value='Linux'):
            self.assertEqual(app.storage_path(), app.Path.home().anchor)
        with patch.object(app.platform, 'system', return_value='Darwin'), \
             patch.object(app.Path, 'exists', return_value=False):
            self.assertEqual(app.storage_path(), app.Path.home().anchor)

    def test_http_routes_without_opening_socket(self):
        class Connection:
            def __init__(self, path):
                self.request = io.BytesIO(f"GET {path} HTTP/1.0\r\n\r\n".encode())
                self.response = bytearray()

            def makefile(self, *_):
                return self.request

            def sendall(self, data):
                self.response.extend(data)

        def request(path):
            connection = Connection(path)
            app.Handler(connection, ("127.0.0.1", 1234), None)
            return bytes(connection.response)

        with patch.object(app, "snapshot", {"timestamp": 123}):
            response = request("/api/metrics")
            self.assertIn(b"200 OK", response)
            self.assertIn(b"Cache-Control: no-store", response)
            self.assertEqual(json.loads(response.split(b"\r\n\r\n")[1]), {"timestamp": 123})
        with patch.object(app, "snapshot", None):
            self.assertIn(b"503", request("/api/metrics"))
        for path in ("/", "/style.css", "/dashboard.js", "/icons.svg"):
            self.assertIn(b"200 OK", request(path))
        self.assertIn(b"404", request("/../app.py"))


if __name__ == "__main__":
    unittest.main()
