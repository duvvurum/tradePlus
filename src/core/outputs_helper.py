"""Shared helper for routing generated report files into the Outputs/ folder.

Every scanner imports `output_path(...)` and joins it with its filename so
all dated reports (CSV / XLSX / HTML) land in a single sibling `Outputs/`
directory next to the project root, regardless of where the calling
script lives or from which working directory it is run.

The folder is created on import so the first call to `output_path(...)`
is always valid. The path is sourced from src.core.config so the rest of
the project stays consistent.
"""

from .config import OUTPUT_DIR


def output_path(filename):
    """Return an absolute path inside Outputs/ for the given filename."""
    import os
    return os.path.join(OUTPUT_DIR, filename)