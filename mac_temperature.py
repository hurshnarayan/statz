"""Read CPU temperature keys from Apple's SMC using the native IOKit API."""
import ctypes as c
import math
import struct
from functools import lru_cache


class Version(c.Structure):
    _fields_ = [("major", c.c_uint8), ("minor", c.c_uint8), ("build", c.c_uint8),
                ("reserved", c.c_uint8), ("release", c.c_uint16)]


class PowerLimits(c.Structure):
    _fields_ = [("version", c.c_uint16), ("length", c.c_uint16),
                ("cpu", c.c_uint32), ("gpu", c.c_uint32), ("memory", c.c_uint32)]


class KeyInfo(c.Structure):
    _fields_ = [("size", c.c_uint32), ("type", c.c_uint32), ("attributes", c.c_uint8)]


class KeyData(c.Structure):
    _fields_ = [("key", c.c_uint32), ("version", Version), ("limits", PowerLimits),
                ("info", KeyInfo), ("result", c.c_uint8), ("status", c.c_uint8),
                ("command", c.c_uint8), ("data", c.c_uint32), ("bytes", c.c_uint8 * 32)]


def decode_temperature(data, kind):
    if kind == "sp78" and len(data) == 2:
        value = struct.unpack(">h", data)[0] / 256
    elif kind == "flt " and len(data) == 4:
        value = struct.unpack("<f", data)[0]
    else:
        return None
    return round(value, 1) if math.isfinite(value) and 0 < value < 150 else None


@lru_cache(maxsize=1)
def connection():
    iokit = c.CDLL('/System/Library/Frameworks/IOKit.framework/IOKit')
    system = c.CDLL('/usr/lib/libSystem.B.dylib')
    iokit.IOServiceMatching.argtypes = [c.c_char_p]
    iokit.IOServiceMatching.restype = c.c_void_p
    iokit.IOServiceGetMatchingService.argtypes = [c.c_uint32, c.c_void_p]
    iokit.IOServiceGetMatchingService.restype = c.c_uint32
    iokit.IOServiceOpen.argtypes = [c.c_uint32, c.c_uint32, c.c_uint32, c.POINTER(c.c_uint32)]
    iokit.IOServiceOpen.restype = c.c_int
    iokit.IOObjectRelease.argtypes = [c.c_uint32]
    iokit.IOConnectCallStructMethod.argtypes = [c.c_uint32, c.c_uint32, c.c_void_p,
                                               c.c_size_t, c.c_void_p, c.POINTER(c.c_size_t)]
    iokit.IOConnectCallStructMethod.restype = c.c_int
    service = iokit.IOServiceGetMatchingService(0, iokit.IOServiceMatching(b'AppleSMC'))
    if not service:
        return None
    handle = c.c_uint32()
    task = c.c_uint32.in_dll(system, 'mach_task_self_').value
    try:
        if iokit.IOServiceOpen(service, task, 0, c.byref(handle)) != 0:
            return None
    finally:
        iokit.IOObjectRelease(service)
    # The process keeps this read-only connection until it exits.
    return iokit, handle


def read_key(iokit, handle, key):
    request, response = KeyData(), KeyData()
    request.key = int.from_bytes(key.encode('ascii'), 'big')
    request.command = 9  # Read key metadata.
    size = c.c_size_t(c.sizeof(response))
    if iokit.IOConnectCallStructMethod(handle, 2, c.byref(request), c.sizeof(request),
                                     c.byref(response), c.byref(size)) != 0 or response.result:
        return None
    length = response.info.size
    if not 0 < length <= 32:
        return None
    kind = response.info.type.to_bytes(4, 'big').decode('ascii', errors='replace')
    request.command = 5  # Read sensor bytes. No write commands are used.
    request.info.size = length
    size = c.c_size_t(c.sizeof(response))
    if iokit.IOConnectCallStructMethod(handle, 2, c.byref(request), c.sizeof(request),
                                     c.byref(response), c.byref(size)) != 0 or response.result:
        return None
    return bytes(response.bytes[:length]), kind


@lru_cache(maxsize=1)
def cpu_keys():
    opened = connection()
    if not opened:
        return ()
    iokit, handle = opened
    count = read_key(iokit, handle, '#KEY')
    keys = {'TC0P', 'TC0D'}
    if count and len(count[0]) == 4:
        for index in range(min(int.from_bytes(count[0], 'big'), 4096)):
            request, response = KeyData(), KeyData()
            request.command, request.data = 8, index  # Read key name by index.
            size = c.c_size_t(c.sizeof(response))
            code = iokit.IOConnectCallStructMethod(handle, 2, c.byref(request), c.sizeof(request),
                                                  c.byref(response), c.byref(size))
            if code == 0 and not response.result:
                key = response.key.to_bytes(4, 'big').decode('ascii', errors='replace')
                if key.startswith('Tp'):
                    keys.add(key)
    return tuple(sorted(keys))


def read_temperature():
    try:
        opened = connection()
        if not opened:
            return None
        iokit, handle = opened
        readings = []
        for key in cpu_keys():
            data = read_key(iokit, handle, key)
            if data:
                readings.append((decode_temperature(*data), key))
        readings = [(value, key) for value, key in readings if value is not None]
        if readings:
            value, key = max(readings)
            return {"value": value, "simulated": False, "source": f"Apple CPU sensor {key}"}
    except (OSError, ValueError, AttributeError):
        pass
    return None
