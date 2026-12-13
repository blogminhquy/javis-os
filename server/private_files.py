"""File primitives for local account data. Windows uses the state directory's ACL."""
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


def private_opener(path, flags):
    """Create with owner-only permissions, and tighten existing files before writing."""
    fd = os.open(path, flags, 0o600)
    try:
        if hasattr(os, "fchmod") and os.fstat(fd).st_mode & 0o077:
            os.fchmod(fd, 0o600)
    except OSError:
        # Some mounted volumes allow writes but do not implement POSIX permissions.
        pass
    return fd


def write_private_text(path, text):
    with open(path, "w", encoding="utf-8", opener=private_opener) as stream:
        stream.write(text)


@contextmanager
def staged_bytes(path: Path, data: bytes, *, sync=False):
    """Stage a private sibling for atomic replacement. Close before renaming on Windows."""
    stream = tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False)
    tmp = Path(stream.name)
    try:
        with stream:
            stream.write(data)
            if sync:
                stream.flush()
                try:
                    os.fsync(stream.fileno())
                except OSError:
                    pass
        yield tmp
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
