"""Bounded spawn pool with deterministic result ordering and partial receipts."""
from dataclasses import dataclass
import multiprocessing
import os
from pathlib import Path
from time import perf_counter, sleep


@dataclass
class PoolOutcome:
    values: dict
    submitted: set
    stop_reason: str | None = None


def peak_process_bytes():
    """Return the current process's lifetime peak RSS/working set, if supported."""
    if os.name != "nt":
        try:
            import resource
            import sys
            peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
            return peak if sys.platform=="darwin" else peak*1024
        except ImportError:
            return None
    import ctypes
    from ctypes import wintypes

    class MemoryCounters(ctypes.Structure):
        _fields_ = [("cb",wintypes.DWORD),("faults",wintypes.DWORD)] + [
            (name,ctypes.c_size_t) for name in
            ("peak","working","peak_paged","paged","peak_nonpaged","nonpaged","pagefile","peak_pagefile")
        ]

    counters = MemoryCounters()
    counters.cb = ctypes.sizeof(counters)
    kernel = ctypes.WinDLL("kernel32")
    get_process = kernel.GetCurrentProcess
    get_process.restype = wintypes.HANDLE
    get_memory = kernel.K32GetProcessMemoryInfo
    get_memory.argtypes = [wintypes.HANDLE,ctypes.POINTER(MemoryCounters),wintypes.DWORD]
    return counters.peak if get_memory(get_process(),ctypes.byref(counters),counters.cb) else None


def map_bounded(function, jobs, *, workers, deadline, cancel_file):
    outcome = PoolOutcome({},set())
    if not jobs:
        return outcome
    if Path(cancel_file).exists() or perf_counter()>=deadline:
        outcome.stop_reason = "cancelled" if Path(cancel_file).exists() else "batch_timeout"
        return outcome
    context = multiprocessing.get_context("spawn")
    pool = context.Pool(processes=min(workers,len(jobs)))
    pending = {}
    next_job = 0

    def harvest():
        for index,future in list(pending.items()):
            if future.ready():
                try:
                    outcome.values[index] = future.get()
                except Exception as exc:
                    outcome.values[index] = type(exc).__name__
                del pending[index]

    try:
        while pending or next_job<len(jobs):
            harvest()
            if not pending and next_job == len(jobs):
                break
            if Path(cancel_file).exists():
                outcome.stop_reason = "cancelled"
                break
            if perf_counter()>=deadline:
                outcome.stop_reason = "batch_timeout"
                break
            while len(pending)<workers and next_job<len(jobs):
                pending[next_job] = pool.apply_async(function,(jobs[next_job],))
                outcome.submitted.add(next_job)
                next_job += 1
            if pending:
                sleep(min(.02,max(0,deadline-perf_counter())))
    except KeyboardInterrupt:
        outcome.stop_reason = "cancelled"
    finally:
        if outcome.stop_reason or pending:
            harvest()
            pool.terminate()
        else:
            pool.close()
        pool.join()
    return outcome
