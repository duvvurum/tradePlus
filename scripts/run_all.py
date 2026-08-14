"""Single entrypoint for running the TradePulse pipeline.

Usage (run from project root):
    python scripts/run_all.py --mode technical       # integrated technical scanner (daily)
    python scripts/run_all.py --mode fundamental     # fundamental_scanner (monthly)
    python scripts/run_all.py --mode sector          # sector_rotation (weekly)
    python scripts/run_all.py --mode master          # master_screen only (uses latest outputs)
    python scripts/run_all.py --mode full            # all scanners + master screen

Backward-compatible aliases (point to the integrated technical scanner):
    python scripts/run_all.py --mode swing           # -> technical
    python scripts/run_all.py --mode advanced        # -> technical
    python scripts/run_all.py --mode ema             # -> technical

Each scanner is invoked in a subprocess so a crash in one doesn't take
down the others. The script ensures sys.path includes the project root
so the package imports resolve.
"""

import argparse
import os
import subprocess
import sys

# Project root (scripts/ is one level under the repository root)
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


# Force every child subprocess (yfinance / curl_cffi / requests) to verify
# against certifi's bundled CA file instead of libcurl's empty default on
# Windows. Without this, the fundamental and sector stages fail every call
# with "curl: (60) SSL certificate problem: unable to get local issuer".
try:
    import certifi
    _CERT_PATH = certifi.where()
    os.environ.setdefault("CURL_CA_BUNDLE", _CERT_PATH)
    os.environ.setdefault("SSL_CERT_FILE", _CERT_PATH)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", _CERT_PATH)
except ImportError:
    _CERT_PATH = None  # certifi missing — fall back to whatever the OS has


PIPELINE = [
    # (mode flag, friendly name, python module path under src/)
    ("technical",   "Technical Scan",      "src.scanners.advanced_swing_scanner"),
    ("fundamental", "Fundamental Scan",    "src.scanners.fundamental_scanner"),
    ("sector",      "Sector Rotation",     "src.scanners.sector_rotation"),
    ("master",      "Master Screen",       "src.analytics.master_screen"),
]

# Backward-compatible aliases that point to the integrated technical scanner.
ALIASES = {
    "advanced": "technical",
    "swing": "technical",
    "ema": "technical",
}

MODES = {flag: (name, module) for flag, name, module in PIPELINE}
for alias, target in ALIASES.items():
    MODES[alias] = MODES[target]


def _run(name, module):
    """Invoke a scanner as a subprocess and surface its return code.

    The subprocess is launched with cwd=PROJECT_ROOT and PYTHONPATH set to
    PROJECT_ROOT so the `src` package resolves regardless of where the user
    invoked run_all.py from. Its stdout/stderr are streamed live so you can
    see progress (and any errors) instead of only an exit code.
    """
    print(f"\n=== {name} ({module}) ===")
    env = os.environ.copy()
    env["PYTHONPATH"] = PROJECT_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    env["PYTHONUNBUFFERED"] = "1"  # child prints flush immediately
    # Carry forward the SSL bundle so yfinance/curl_cffi in the child can verify
    if _CERT_PATH:
        env.setdefault("CURL_CA_BUNDLE", _CERT_PATH)
        env.setdefault("SSL_CERT_FILE", _CERT_PATH)
        env.setdefault("REQUESTS_CA_BUNDLE", _CERT_PATH)
    rc = subprocess.call(
        [sys.executable, "-u", "-m", module],
        cwd=PROJECT_ROOT,
        env=env,
    )
    if rc != 0:
        print(f"!! {name} exited with code {rc}")
    return rc


def main():
    parser = argparse.ArgumentParser(description="TradePulse pipeline orchestrator.")
    parser.add_argument(
        "--mode",
        default="full",
        choices=sorted(list(MODES.keys()) + ["full"]),
        help="Which stage to run. 'full' runs everything.",
    )
    args = parser.parse_args()

    to_run = PIPELINE if args.mode == "full" else [(args.mode,) + MODES[args.mode]]

    rc_total = 0
    for _flag, name, module in to_run:
        rc = _run(name, module)
        rc_total = rc_total or rc

    if rc_total == 0:
        print("\n[run_all] Pipeline complete.")
    else:
        print(f"\n[run_all] Pipeline finished with errors (rc={rc_total}).")
    sys.exit(rc_total)


if __name__ == "__main__":
    main()