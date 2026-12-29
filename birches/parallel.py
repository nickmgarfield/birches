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
    """Calls a function with each set of arguments, sharing the work among processes.

    A single case runs in the current process, and so does a call from within one of the extra processes. The function
    must be importable, so it cannot be a lambda. A script that gets here needs the usual `if __name__ == "__main__":`.

    Args:
        function (Callable): The function to call.
        cases (list[tuple]): The arguments of each call.
        chunk_size (int): Number of calls that a process takes on at a time.

    Returns:
        list: The results, in the order of the cases.
    """
    if len(cases) < 2 or os.cpu_count() == 1 or multiprocessing.parent_process() is not None:
        return [function(*case) for case in cases]
    return list(_create_pool().map(function, *zip(*cases, strict=True), chunksize=chunk_size))
