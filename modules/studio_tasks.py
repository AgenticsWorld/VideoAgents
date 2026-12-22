"""Small, process-safe status files for media calls made by a studio turn.

Only an opaque task ID, output basename and timing are recorded. No provider
response, reference URL, key or prompt crosses this boundary.
"""
from contextlib import contextmanager
import errno
import functools
import json
import os
from pathlib import Path
import threading
import time
import uuid


def _write(path, data):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except OSError:
        pass  # Telemetry must never turn a successful paid request into a retry.


@contextmanager
def _slot(directory):
    """One file lock per slot, shared by CLI processes and threads in this turn."""
    from modules import file_lock
    directory.mkdir(exist_ok=True, parents=True)
    limit = max(1, min(50, int(os.environ.get("VIDEOAGENTS_MEDIA_CONCURRENCY", "1"))))
    while True:
        for i in range(limit):
            with (directory / f"slot-{i}.lock").open("a+b") as handle:
                try:
                    if file_lock.fcntl:
                        lock = file_lock.fcntl
                        lock.flock(handle, lock.LOCK_EX | lock.LOCK_NB)
                    elif file_lock.msvcrt:
                        handle.seek(0)
                        file_lock.msvcrt.locking(handle.fileno(), file_lock.msvcrt.LK_NBLCK, 1)
                    else:
                        raise RuntimeError("No media slot locking implementation")
                except OSError as exc:
                    if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    continue
                yield
                return  # Closing the file releases the lock, even on process exit.
        time.sleep(0.15)


@contextmanager
def _external_heartbeat(directory):
    """Keep the external session visible while a synchronous provider call blocks."""
    if os.environ.get("VIDEOAGENTS_EXTERNAL") != "1":
        yield
        return
    stopped = threading.Event()

    def pulse():
        while not stopped.wait(60):
            try:
                os.utime(directory, None)
            except OSError:
                return

    try:
        threading.Thread(target=pulse, daemon=True).start()
    except RuntimeError:
        pass  # Progress reporting must never prevent a media call.
    try:
        yield
    finally:
        stopped.set()


def track(kind):
    def decorate(fn):
        @functools.wraps(fn)
        def call(*args, **kw):
            directory = os.environ.get("VIDEOAGENTS_TASK_DIR")
            if not directory:
                return fn(*args, **kw)
            output = kw.get("output", args[1] if len(args) > 1 else "")
            name = Path(str(output).split("?", 1)[0]).name[:120]
            uid = uuid.uuid4().hex
            path = Path(directory) / (uid + ".json")
            data = dict(id=uid, kind=kind, label=name, status="queued", started=time.time())
            _write(path, data)
            try:
                with _slot(path.parent), _external_heartbeat(path.parent):
                    data.update(status="running", started=time.time())
                    _write(path, data)
                    result = fn(*args, **kw)
            except BaseException:
                data.update(status="error", ended=time.time())
                raise
            else:
                data.update(status="done", ended=time.time())
                return result
            finally:
                _write(path, data)
        return call
    return decorate
