"""Shared test helpers (not a test module)."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile

SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if SRC not in sys.path:
    sys.path.insert(0, SRC)

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DEMO = os.path.join(ROOT, "demo")

from kotoba_forge import chunk, cli, extract  # noqa: E402


def read_json(path):
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def write_json(obj, path, bom=False):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8") as f:
        json.dump(obj, f, ensure_ascii=False)


def read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


TRANS = read_json(os.path.join(DEMO, "expected", "translations.json"))


def snapshot(top):
    """{relative path: bytes | '<dir>' | '<link>target'} for a tree."""
    snap = {}
    for dirpath, dirnames, filenames in os.walk(top):
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, top)
            if os.path.islink(full):
                snap[rel] = "<link>" + os.readlink(full)
            elif os.path.isdir(full):
                snap[rel] = "<dir>"
            else:
                snap[rel] = read_bytes(full)
    return snap


def run_cli(argv):
    """Run kotoba in-process; return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(argv)
    return code, out.getvalue(), err.getvalue()


def quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
        return fn(*a, **k)


class DemoProject:
    """A scratch copy of demo/ plus translated batches."""

    def __init__(self, prefix="kotoba-test-"):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix=prefix))
        self.game = os.path.join(self.tmp, "game")
        shutil.copytree(os.path.join(DEMO, "data"),
                        os.path.join(self.game, "data"))
        shutil.copytree(os.path.join(DEMO, "js"),
                        os.path.join(self.game, "js"))
        self.data = os.path.join(self.game, "data")
        self.plugins_js = os.path.join(self.game, "js", "plugins.js")
        self.batches = os.path.join(self.tmp, "batches")

    def entries(self):
        return extract.extract_dir(self.data, plugins_js=self.plugins_js)

    def write_batches(self, mutate=None, trans=None, bdir=None):
        trans = TRANS if trans is None else trans
        bdir = bdir or self.batches
        src = chunk.make_batches(self.entries(), size=250)[0]
        zh = [{**e, "zh": trans.get(e["jp"], "")} for e in src]
        if mutate:
            zh = mutate(zh)
        write_json(src, os.path.join(bdir, "batch-001.json"))
        write_json(zh, os.path.join(bdir, "batch-001-zh.json"))
        return src, zh

    def cleanup(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def leftovers(top):
    """Stage/backup/tmp directories or files left behind under ``top``."""
    out = []
    for dirpath, dirnames, filenames in os.walk(top):
        for n in dirnames + filenames:
            if n.startswith((".kotoba-stage-", ".kotoba-backup-",
                             ".kotoba-tmp-")):
                out.append(os.path.relpath(os.path.join(dirpath, n), top))
    return out
