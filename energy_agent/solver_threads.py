"""Scoped HiGHS thread option for isolated worker processes."""
from contextlib import contextmanager
from contextvars import ContextVar
import warnings

_THREADS = ContextVar("highs_threads",default=None)


@contextmanager
def highs_threads(threads):
    token = _THREADS.set(threads)
    try:
        yield
    finally:
        _THREADS.reset(token)


def solve_milp(solver,*args,options,**kwargs):
    threads = _THREADS.get()
    if threads is None:
        return solver(*args,options=options,**kwargs)
    # SciPy forwards this native HiGHS option and warns about the untyped key.
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore",message=r"Unrecognized options detected:.*threads.*",
                                category=RuntimeWarning)
        return solver(*args,options={**options,"threads":threads},**kwargs)
