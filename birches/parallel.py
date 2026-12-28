"""Runs simulations on all processor cores."""

import atexit
import concurrent.futures
import functools
import multiprocessing
import os
from collections.abc import Callable

import threadpoolctl


def _limit_threads() -> None:
    threadpoolctl.threadpool_limits(1)


@functools.cache
def _create_pool() -> concurrent.futures.ProcessPoolExecutor:
    # Plain forks of a program with threads, such as the web server of homescan, can hang.
    method = "forkserver" if "forkserver" in multiprocessing.get_all_start_methods() else "spawn"
    context = multiprocessing.get_context(method)
    if method == "forkserver":
        context.set_forkserver_preload(["birches.house"])
    # One process on each core is enough. NumPy would otherwise start threads for every core in each of them.
    pool = concurrent.futures.ProcessPoolExecutor(os.cpu_count(), mp_context=context, initializer=_limit_threads)
    atexit.register(pool.shutdown)
    return pool


def run_in_parallel(function: Callable, cases: list[tuple], chunk_size: int = 1) -> list:
    """Calls a function with each set of arguments, and returns the results in the same order.

    The work is shared among processes, unless there is only one case or this is such a process already. The function
    must be importable, so it cannot be a lambda. A script that gets here needs the usual `if __name__ == "__main__":`.
    """
    if len(cases) < 2 or os.cpu_count() == 1 or multiprocessing.parent_process() is not None:
        return [function(*case) for case in cases]
    return list(_create_pool().map(function, *zip(*cases, strict=True), chunksize=chunk_size))
