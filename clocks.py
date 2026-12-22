"""Receive real CPU cluster clocks from Apple's NUL-separated plist stream."""
import math
import os
import plistlib
import select
import threading
import time
from xml.parsers.expat import ExpatError

_lock = threading.Lock()
_sample = (0, [])


def parse_clocks(record):
    report = plistlib.loads(record)
    processor = report.get("processor", {})
    if not isinstance(processor, dict):
        return []
    clusters = processor.get("clusters") or [processor]
    result = []
    for cluster in clusters:
        if not isinstance(cluster, dict):
            continue
        hz = cluster.get("freq_hz")
        if isinstance(hz, (int, float)) and not isinstance(hz, bool) and math.isfinite(hz) and hz >= 0:
            result.append({"name": str(cluster.get("name") or "CPU"), "mhz": round(hz / 1_000_000)})
    return result


def read_stream(stream, stop=None):
    global _sample
    pending = b""
    while stop is None or not stop.is_set():
        if stop is not None:
            # Poll the pipe without holding Python's buffered stdin lock. This
            # lets shutdown stop and join this thread even while input is idle.
            try:
                if not select.select([stream], [], [], 0.2)[0]:
                    continue
                chunk = os.read(stream.fileno(), 65536)
            except (OSError, ValueError):
                return
        else:
            chunk = stream.read1(65536)
        if not chunk:
            return
        pending += chunk
        while b"\0" in pending:
            record, pending = pending.split(b"\0", 1)
            if not record.strip():
                continue
            try:
                clusters = parse_clocks(record.strip())
            except (ValueError, TypeError, AttributeError, plistlib.InvalidFileException, ExpatError):
                continue
            if clusters:
                with _lock:
                    _sample = (time.monotonic(), clusters)
        if len(pending) > 2_000_000:
            pending = b""


def live_clocks():
    with _lock:
        timestamp, clusters = _sample
    # Never present a stopped collector's last reading as a live measurement.
    return clusters if time.monotonic() - timestamp <= 5 else []
