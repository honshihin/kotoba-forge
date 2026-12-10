"""Exit codes and the exceptions the CLI maps to them.

0  success
1  the command ran but found problems the user must handle
   (QA errors, skipped translation entries, plugins.js not patched)
2  usage or configuration error
3  input data could not be read or parsed
4  refused for safety: an output would land in the source project or
   overwrite an input (see paths.py); nothing was written
5  unexpected internal or I/O error
"""
from __future__ import annotations

EXIT_OK = 0
EXIT_FINDINGS = 1
EXIT_USAGE = 2
EXIT_INPUT = 3
EXIT_UNSAFE = 4
EXIT_INTERNAL = 5


class KotobaError(Exception):
    exit_code = EXIT_INTERNAL


class ConfigError(KotobaError):
    exit_code = EXIT_USAGE


class InputDataError(KotobaError):
    exit_code = EXIT_INPUT
