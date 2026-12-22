"""Run against actual Linux counters in CI, without sudo or mocked readings."""
import json
import os
import signal
import socket
import subprocess
import sys
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import urlopen


@unittest.skipUnless(sys.platform.startswith('linux'), 'Requires a real Linux runtime')
class LinuxLiveTests(unittest.TestCase):
    def test_real_metrics_update_and_server_stops_cleanly(self):
        with socket.socket() as reservation:
            reservation.bind(('127.0.0.1', 0))
            port = reservation.getsockname()[1]
        env = dict(os.environ, PORT=str(port), STATZ_CLOCK_STREAM='0')
        process = subprocess.Popen([sys.executable, 'app.py'], env=env,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        address = f'http://127.0.0.1:{port}'
        samples = []
        try:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                self.assertIsNone(process.poll(), 'Server exited during startup')
                try:
                    with urlopen(address + '/api/metrics', timeout=1) as response:
                        data = json.load(response)
                    if not samples or data['timestamp'] != samples[-1]['timestamp']:
                        samples.append(data)
                    if len(samples) >= 2 and data['hardware']['status'] == 'ready':
                        break
                except (HTTPError, URLError, TimeoutError):
                    pass
                time.sleep(0.1)
            self.assertGreaterEqual(len(samples), 2, 'No fresh Linux samples arrived')
            data = samples[-1]
            self.assertGreaterEqual(data['cpu']['percent'], 0)
            self.assertLessEqual(data['cpu']['percent'], 100)
            self.assertGreater(len(data['cpu']['cores']), 0)
            for key in ('memory', 'disk'):
                self.assertGreater(data[key]['total'], 0)
                self.assertGreaterEqual(data[key]['used'], 0)
            self.assertGreaterEqual(data['disk']['free'], 0)
            self.assertGreaterEqual(data['network']['download'], 0)
            self.assertGreaterEqual(data['network']['upload'], 0)
            self.assertIsInstance(data['temperature']['simulated'], bool)
            self.assertEqual(data['hardware']['platform'], 'Linux')
            self.assertTrue(data['hardware']['cpu_model'])
            self.assertEqual(data['cpu']['clock_clusters'], [])
            for path in ('/', '/style.css', '/dashboard.js', '/icons.svg'):
                with urlopen(address + path, timeout=2) as response:
                    self.assertEqual(response.status, 200)
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate()
                self.fail('Linux server did not stop after Ctrl+C')
        self.assertEqual(process.returncode, 0, stdout + stderr)
        self.assertNotIn('Traceback', stderr)
        self.assertNotIn('Fatal Python error', stderr)
