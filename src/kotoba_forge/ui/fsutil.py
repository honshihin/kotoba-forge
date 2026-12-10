"""Small file helpers for the UI: atomic writes and file versions."""
from __future__ import annotations

import hashlib
import json
import os
import tempfile


def version_of(path):
    """Content hash of a file, or "none" if missing. Detects edits made
    outside the UI between load and save."""
    try:
        with open(path, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()[:16]
    except FileNotFoundError:
        return "none"


def write_atomic(path, data):
    """Write bytes via a temp file in the same folder + os.replace."""
    d = os.path.dirname(os.path.abspath(path))
    os.makedirs(d, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".kotoba-tmp-", dir=d)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def dump_json(obj):
    return json.dumps(obj, ensure_ascii=False, indent=1).encode("utf-8")
