from __future__ import annotations

import threading
import weakref
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from dopie.bootstrap import folder_lock

_thread_locks: weakref.WeakValueDictionary[Path, threading.RLock] = weakref.WeakValueDictionary()
_registry_lock = threading.Lock()
_held_transactions = threading.local()


@contextmanager
def shared_folder_transaction(path: Path, *, read_only: bool = False) -> Iterator[None]:
    path = path.resolve()
    with _registry_lock:
        thread_lock = _thread_locks.setdefault(path, threading.RLock())
    with thread_lock:
        held = getattr(_held_transactions, "paths", None)
        if held is None:
            held = _held_transactions.paths = set()
        if path in held:
            yield
            return
        with folder_lock(path, mode="read" if read_only else "write"):
            held.add(path)
            try:
                yield
            finally:
                held.remove(path)
