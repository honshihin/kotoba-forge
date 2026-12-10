"""Output-path safety: never write into the source project.

Two rules, checked before anything is written:

1. Build output must not land in a protected subtree of the source
   project: its data/ (and the --src directory itself), js/, img/ and
   audio/. A build directory elsewhere under the project root, such as
   ``game/build``, is fine.
2. font-subset must not overwrite one of its own input files.

"Lands in" means equal to, inside, or containing a protected subtree,
including through ``..``, symlinks and case-only differences. Each pair
of paths is compared twice:

* lexically, after ``realpath`` + ``normpath`` + ``normcase``. The
  string helpers take a ``pathmod`` argument (``posixpath`` or
  ``ntpath``) so the Windows rules can be unit-tested on any OS;
* by file identity (``st_dev``, ``st_ino``) of the deepest existing
  ancestor. This catches aliases that strings cannot see, such as
  case-insensitive file systems or a directory reached through a
  symlink. Path parts that do not exist yet are compared case-
  insensitively, which can only err towards refusing.

A refusal raises ``UnsafeOutputError``; the CLI maps it to exit code 4.
"""
from __future__ import annotations

import ntpath
import os

EXIT_UNSAFE_OUTPUT = 4

PROTECTED_DIRS = ("data", "js", "img", "audio")


class UnsafeOutputError(Exception):
    """Raised before any write when an output would hit protected input."""


# ------------------------------------------------------------ output root

def resolve_out_root(out, pathmod=os.path):
    """Interpret a backfill ``--out`` value.

    Returns ``(root, data_dir, js_dir)``:

    * ``.../data`` (any case) is the data directory itself, as in v0.2.0;
      ``plugins.js`` goes to its sibling ``js/``.
    * anything else is a build root that receives ``data/`` and ``js/``.
    """
    norm = pathmod.normpath(out)
    if pathmod.basename(norm).lower() == "data":
        root = pathmod.dirname(norm) or pathmod.curdir
        return root, norm, pathmod.join(root, "js")
    return norm, pathmod.join(norm, "data"), pathmod.join(norm, "js")


def protected_subtrees(src_data_dir, pathmod=os.path):
    """Return ``[(label, path)]`` for the source project's protected trees.

    The project root is the parent of the data directory, the same rule
    extract and backfill use to find ``js/plugins.js``.
    """
    src = pathmod.normpath(pathmod.abspath(src_data_dir)) \
        if pathmod is os.path else pathmod.normpath(src_data_dir)
    root = pathmod.dirname(src)
    out = [("source data directory (--src)", src)]
    for name in PROTECTED_DIRS:
        p = pathmod.join(root, name)
        if pathmod.normcase(p) != pathmod.normcase(src):
            out.append((f"source {name}/", p))
    return out


# ------------------------------------------------------- lexical compare

def _strip_win_prefix(p):
    # \\?\C:\x -> C:\x ; \\?\UNC\server\share -> \\server\share
    if p.startswith("\\\\?\\") or p.startswith("//?/"):
        rest = p[4:]
        if rest[:4].upper() in ("UNC\\", "UNC/"):
            return "\\\\" + rest[4:]
        return rest
    return p


def lexical_key(path, pathmod=os.path):
    """Normalised component tuple used for string comparison.

    ``path`` must already be absolute when ``pathmod`` is not ``os.path``.
    """
    if pathmod is ntpath:
        path = _strip_win_prefix(path)
    if pathmod is os.path:
        path = os.path.realpath(os.path.abspath(path))
        if pathmod is ntpath:
            path = _strip_win_prefix(path)
    p = pathmod.normcase(pathmod.normpath(path))
    drive, rest = pathmod.splitdrive(p)
    sep = "\\" if pathmod is ntpath else "/"
    parts = tuple(x for x in rest.split(sep) if x)
    return (drive,) + parts


def _within(a, b):
    """True if component tuple ``a`` equals ``b`` or lies inside it."""
    return len(a) >= len(b) and a[:len(b)] == b


def lexical_overlap(a, b, pathmod=os.path):
    """True if ``a`` and ``b`` are equal or one contains the other."""
    ka, kb = lexical_key(a, pathmod), lexical_key(b, pathmod)
    return _within(ka, kb) or _within(kb, ka)


# ------------------------------------------------------ identity compare

def _anchor(path):
    """Split a real path into its existing ancestors and missing tail.

    Returns ``(ancestors, tail)`` where ``ancestors`` lists
    ``(path, (st_dev, st_ino))`` from the deepest existing directory up
    to the file-system root, and ``tail`` lists the missing components.
    """
    p = os.path.realpath(os.path.abspath(path))
    tail = []
    while not os.path.exists(p):
        parent, name = os.path.split(p)
        if parent == p:
            break
        tail.insert(0, name)
        p = parent
    ancestors = []
    cur = p
    while True:
        try:
            st = os.stat(cur)
            ancestors.append((cur, (st.st_dev, st.st_ino)))
        except OSError:
            pass
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return ancestors, tail


def _components_below(ancestors, tail, anchor_id):
    """Components of a path below the ancestor with ``anchor_id``."""
    if not ancestors:
        return None
    deepest = ancestors[0][0]
    for anc_path, ident in ancestors:
        if ident == anchor_id:
            rel = os.path.relpath(deepest, anc_path)
            parts = [] if rel == os.curdir else rel.replace("\\", "/").split("/")
            return parts + tail
    return None


def _identity_within(a, b):
    """True if ``a`` is ``b`` or inside it, judged by file identity."""
    b_anc, b_tail = _anchor(b)
    if not b_anc:
        return False
    a_anc, a_tail = _anchor(a)
    below = _components_below(a_anc, a_tail, b_anc[0][1])
    if below is None:
        return False
    if len(below) < len(b_tail):
        return False
    return all(x.casefold() == y.casefold()
               for x, y in zip(below, b_tail))


def paths_overlap(a, b):
    """True if two real paths are equal or nested, by any comparison."""
    if lexical_overlap(a, b):
        return True
    return _identity_within(a, b) or _identity_within(b, a)


def same_file(a, b):
    """True if two paths name the same file (by string or identity)."""
    if lexical_key(a) == lexical_key(b):
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:
        return False


# ---------------------------------------------------------------- guards

def _show(p):
    """Display a path relative to the cwd when that is shorter."""
    ap = os.path.abspath(p)
    try:
        rel = os.path.relpath(ap)
    except ValueError:  # different drive on Windows
        return ap
    return rel if not rel.startswith(os.pardir + os.sep) and rel != os.pardir \
        and len(rel) < len(ap) else ap


def guard_outputs(src_data_dir, outputs):
    """Refuse if any output would land in a protected source subtree.

    ``outputs`` is ``[(label, path)]``. Raises ``UnsafeOutputError`` with
    a readable explanation; returns ``None`` when every output is safe.
    """
    protected = protected_subtrees(src_data_dir)
    for out_label, out_path in outputs:
        if not out_path:
            continue
        for prot_label, prot_path in protected:
            if paths_overlap(out_path, prot_path):
                raise UnsafeOutputError(
                    "refusing to write: the " + out_label + " would land in "
                    "the source project.\n"
                    f"  {out_label}: {_show(out_path)}\n"
                    f"  overlaps {prot_label}: {_show(prot_path)}\n"
                    "  Nothing was written. Use a separate build directory, "
                    "e.g. --out build (writes build/data and build/js); a "
                    "build directory inside the project root, such as "
                    "game/build, is fine.")


def guard_backfill(src_data_dir, data_dir, js_dir):
    guard_outputs(src_data_dir, [("output data directory", data_dir),
                                 ("output js directory", js_dir)])


def guard_not_inputs(outputs, inputs,
                     hint="Choose an --out-dir that is not the directory of "
                          "the input font."):
    """Refuse if an output file would overwrite one of the input files.

    ``outputs`` and ``inputs`` are lists of file paths.
    """
    for out in outputs:
        for inp in inputs:
            if inp and same_file(out, inp):
                raise UnsafeOutputError(
                    "refusing to write: an output file would overwrite an "
                    "input file.\n"
                    f"  input:  {_show(inp)}\n"
                    f"  output: {_show(out)}\n"
                    "  Nothing was written. " + hint)
