"""Cache files that other threads and processes may read or write at the same time."""

import os
import threading
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def replacing(path):
    """A name to write to that becomes `path` when the block succeeds. Every writer gets its own."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    own = f"{path.stem}.{os.getpid()}-{threading.get_ident()}.part{path.suffix}"
    partial = path.with_name(own)
    try:
        yield partial
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)


def write_atomic(path, text):
    """Replace the file in one step, so nobody reads a partly written one."""
    with replacing(path) as partial:
        partial.write_text(text)


def prune(folder, max_bytes, suffixes=(".json",)):
    """Delete the oldest cache files until the folder holds at most `max_bytes`; returns how many.

    Files sharing a name, such as a raster and its description, go together.
    """
    entries = {}
    for path in Path(folder).glob("*"):
        if path.suffix not in suffixes:
            continue
        try:
            stat = path.stat()
        except FileNotFoundError:
            continue
        entry = entries.setdefault(path.stem, [0.0, 0, []])
        entry[0] = max(entry[0], stat.st_mtime)
        entry[1] += stat.st_size
        entry[2].append(path)
    total = sum(size for _, size, _ in entries.values())
    removed = 0
    for _, size, paths in sorted(entries.values(), key=lambda e: e[0]):
        if total <= max_bytes:
            break
        # The description goes last: without it, what is left counts as not cached.
        for path in sorted(paths, key=lambda p: p.suffix != ".json"):
            path.unlink(missing_ok=True)
            removed += 1
        total -= size
    return removed
