import ctypes
import struct
import unittest
from unittest.mock import patch

import app
import hardware
import mac_temperature


class NativeSensorTests(unittest.TestCase):
    def test_sensor_bytes_and_invalid_readings(self):
        self.assertEqual(ctypes.sizeof(mac_temperature.KeyData), 80)
        self.assertEqual(mac_temperature.decode_temperature(b'\x32\x80', 'sp78'), 50.5)
        self.assertEqual(mac_temperature.decode_temperature(struct.pack('<f', 52.25), 'flt '), 52.2)
        for value in (float('nan'), float('inf'), -10, 200):
            self.assertIsNone(mac_temperature.decode_temperature(struct.pack('<f', value), 'flt '))
        self.assertIsNone(mac_temperature.decode_temperature(b'\0\0', 'ui16'))

    def test_hottest_readable_cpu_sensor_is_real(self):
        def read(_iokit, _handle, key):
            return (struct.pack('<f', 61 if key == 'Tp01' else 49), 'flt ')

        with patch.object(mac_temperature, 'connection', return_value=(object(), 1)), \
             patch.object(mac_temperature, 'cpu_keys', return_value=('Tp01', 'Tp05')), \
             patch.object(mac_temperature, 'read_key', side_effect=read):
            value = mac_temperature.read_temperature()
        self.assertEqual(value['value'], 61)
        self.assertFalse(value['simulated'])

    def test_sensor_access_denied_is_not_a_real_reading(self):
        with patch.object(mac_temperature, 'connection', return_value=None):
            self.assertIsNone(mac_temperature.read_temperature())

    def test_dashboard_uses_native_mac_temperature(self):
        actual = {'value': 59, 'simulated': False, 'source': 'Apple CPU sensor Tp01'}
        with patch.object(app.platform, 'system', return_value='Darwin'), \
             patch.object(app, 'mac_temperature', return_value=actual):
            self.assertEqual(app.temperature(10), actual)

    def test_native_ram_speed_property_preserves_units(self):
        tree = '"dimm-speeds" = <"5600 MHz","8533 MT/s","unknown">'
        with patch.object(hardware, 'command', return_value=tree):
            self.assertEqual(hardware.mac_memory_speeds(), ['5600 MHz', '8533 MT/s'])
        with patch.object(hardware, 'command', return_value='"dramcfg-data" = <33010000>'):
            self.assertEqual(hardware.mac_memory_speeds(), [])
