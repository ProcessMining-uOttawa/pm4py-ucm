"""What this process takes in memory, and giving back what it can."""
from __future__ import annotations

import gc
import sys


def freed() -> int:
    """What this process takes (:func:`own_memory`), once what nothing refers
    to is returned to the system."""
    gc.collect()
    if sys.platform == "linux":
        import ctypes
        try:
            ctypes.CDLL(None).malloc_trim(0)
        except (OSError, AttributeError):
            pass                        # another C library than glibc
    return own_memory()


def own_memory() -> int:
    """In bytes: what is reserved on Windows, where the limit counts that,
    and what is in use elsewhere; 0 if it cannot be known."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):   # PROCESS_MEMORY_COUNTERS_EX
            _fields_ = [("size", wintypes.DWORD), ("faults", wintypes.DWORD)
                        ] + [(f"n{i}", ctypes.c_size_t) for i in range(8)
                             ] + [("private", ctypes.c_size_t)]
        k32 = ctypes.WinDLL("kernel32")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        k32.K32GetProcessMemoryInfo.argtypes = [
            wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD]
        got = Counters(size=ctypes.sizeof(Counters))
        return int(got.private) if k32.K32GetProcessMemoryInfo(
            k32.GetCurrentProcess(), ctypes.byref(got), got.size) else 0
    if sys.platform == "linux":
        import os
        with open("/proc/self/statm", "rb") as fh:
            return int(fh.read().split()[1]) * os.sysconf("SC_PAGE_SIZE")
    import os
    import subprocess
    try:
        return 1024 * int(subprocess.run(
            ["ps", "-o", "rss=", "-p", str(os.getpid())], timeout=5,
            capture_output=True, text=True).stdout or 0)
    except (OSError, ValueError, subprocess.SubprocessError):
        return 0
