import io
import os
import plistlib
import threading
import unittest
from unittest.mock import patch

import clocks


def report(clusters):
    return plistlib.dumps({"processor": {"clusters": clusters}})


class ClockTests(unittest.TestCase):
    def test_idle_reader_stops_without_waiting_for_input(self):
        read_fd, write_fd = os.pipe()
        stop, waiting = threading.Event(), threading.Event()
        native_select = clocks.select.select

        def select_pipe(*args):
            waiting.set()
            return native_select(*args)

        with os.fdopen(read_fd, 'rb', buffering=0) as stream:
            reader = threading.Thread(target=clocks.read_stream, args=(stream, stop))
            try:
                with patch.object(clocks.select, 'select', side_effect=select_pipe):
                    reader.start()
                    self.assertTrue(waiting.wait(1))
                    stop.set()
                    reader.join(timeout=1)
                    self.assertFalse(reader.is_alive())
            finally:
                stop.set()
                os.close(write_fd)
                reader.join(timeout=1)

    def test_real_units_and_individual_cluster_names(self):
        data = report([{"name": "E-Cluster", "freq_hz": 972000000},
                       {"name": "P0-Cluster", "freq_hz": 3200000000}])
        self.assertEqual(clocks.parse_clocks(data), [
            {"name": "E-Cluster", "mhz": 972}, {"name": "P0-Cluster", "mhz": 3200}])

    def test_intel_clock_and_rejected_values(self):
        data = plistlib.dumps({"processor": {"freq_hz": 2600000000}})
        self.assertEqual(clocks.parse_clocks(data), [{"name": "CPU", "mhz": 2600}])
        self.assertEqual(clocks.parse_clocks(report([{"freq_hz": -1}, {"freq_hz": "3000"}])), [])
        self.assertEqual(clocks.parse_clocks(report([{"freq_hz": 0}])), [{"name": "CPU", "mhz": 0}])

    def test_split_records_and_expiry_after_reader_stops(self):
        class SplitStream:
            def __init__(self, data):
                self.data = io.BytesIO(data)

            def read1(self, _size):
                return self.data.read(17)

        data = report([{"name": "P-Cluster", "freq_hz": 3200000000}])
        stream = SplitStream(b"invalid\0<plist>broken\0" + data + b"\0")
        with patch.object(clocks, "_sample", (0, [])), \
             patch.object(clocks.time, "monotonic", return_value=100) as now:
            clocks.read_stream(stream)
            self.assertEqual(clocks.live_clocks(), [{"name": "P-Cluster", "mhz": 3200}])
            now.return_value = 106
            self.assertEqual(clocks.live_clocks(), [])

    def test_newest_record_replaces_previous_reading(self):
        stream = io.BytesIO(report([{"freq_hz": 1000000000}]) + b"\0" +
                            report([{"freq_hz": 2400000000}]) + b"\0")
        with patch.object(clocks, "_sample", (0, [])):
            clocks.read_stream(stream)
            self.assertEqual(clocks.live_clocks()[0]["mhz"], 2400)
