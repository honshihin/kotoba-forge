"""Staged build output with best-effort rollback (KF-202).

A build is produced in three steps:

1. ``Stage``: every output file is written into a hidden directory
   inside the build root (``<root>/.kotoba-stage-XXXX``), so it lives on
   the same file system as its final location. Nothing outside the
   stage directory is touched.
2. ``validate``: the caller re-reads the staged files (JSON parses,
   plugins.js structure) before anything is installed.
3. ``install``: files are moved into place one by one with
   ``os.replace``. Before each move an existing target is moved aside
   into ``<root>/.kotoba-backup-XXXX``. If any move fails, every file
   installed so far is removed and every moved-aside file is put back,
   then the error is re-raised.

What this does and does not promise:

* Each single file replacement is atomic on the same file system.
* The set of files is not one transaction. A crash of the whole process
  (power loss, kill -9) in the middle of step 3 can leave a mix of old
  and new files plus a ``.kotoba-backup-*`` directory that holds the
  old ones. A normal exception is rolled back.
* Directories created during install (for example ``build/js``) are not
  removed on rollback. Files in the build directory that this build
  does not produce are left alone.
"""
from __future__ import annotations

import errno
import os
import shutil
import tempfile

# Indirection so tests can inject a failure into the install step.
_replace = os.replace


class InstallError(Exception):
    """Install failed; the previous build was restored (or not, see text)."""


def _move(src, dst):
    try:
        _replace(src, dst)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        # Different file system: copy next to the target, then replace.
        fd, tmp = tempfile.mkstemp(prefix=".kotoba-tmp-",
                                   dir=os.path.dirname(dst))
        os.close(fd)
        try:
            shutil.copyfile(src, tmp)
            _replace(tmp, dst)
        except BaseException:
            if os.path.exists(tmp):
                os.remove(tmp)
            raise
        os.remove(src)


class Stage:
    """A staging directory for one build. Use as a context manager: the
    directory is always removed on exit."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        os.makedirs(self.root, exist_ok=True)
        self.dir = tempfile.mkdtemp(prefix=".kotoba-stage-", dir=self.root)
        self.items = []  # (staged path, target path)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.cleanup()
        return False

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def add(self, target, data):
        """Stage ``data`` (bytes) for ``target``; return the staged path."""
        staged = os.path.join(self.dir, str(len(self.items)))
        with open(staged, "wb") as f:
            f.write(data)
        self.items.append((staged, target))
        return staged

    def install(self):
        """Move every staged file into place, rolling back on failure."""
        backup = tempfile.mkdtemp(prefix=".kotoba-backup-", dir=self.root)
        done = []  # [target, backup path or None, installed?]
        try:
            for i, (staged, target) in enumerate(self.items):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                rec = [target, None, False]
                done.append(rec)
                if os.path.lexists(target):
                    bak = os.path.join(backup, str(i))
                    _move(target, bak)
                    rec[1] = bak
                _move(staged, target)
                rec[2] = True
        except BaseException as e:
            problems = _rollback(done)
            if problems:
                raise InstallError(
                    f"install failed ({e}); rollback was incomplete, the "
                    "previous files are kept in "
                    f"{os.path.relpath(backup)}: " + "; ".join(problems)
                ) from e
            shutil.rmtree(backup, ignore_errors=True)
            raise InstallError(
                f"install failed ({e}); the previous build was restored"
            ) from e
        shutil.rmtree(backup, ignore_errors=True)


def _rollback(done):
    problems = []
    for target, bak, installed in reversed(done):
        try:
            if installed and os.path.lexists(target):
                os.remove(target)
            if bak is not None:
                os.replace(bak, target)
        except OSError as e:
            problems.append(f"{target}: {e}")
    return problems
