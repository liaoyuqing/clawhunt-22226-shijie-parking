"""Black-box verifier runner for the independent review.

Usage (from this directory):
    python run_verifier.py --target ref
    python run_verifier.py --target initial --keep
    python run_verifier.py --target ref --tests tests/test_ui.py

Environment overrides (all optional):
    IR_BLACKBOX  directory that contains <target>/shijie_parking copies (default: <verifier>/../blackbox)
    IR_PYTHON    Python interpreter used to start the application copy and seed it (default: this interpreter)
    IR_TARGET    ref | initial (default: ref; --target wins)
    IR_RUNS      working directory for per-test application copies (default: <verifier>/runs)
    IR_KEEP      0/empty = delete working copies afterwards; 1 = keep them for inspection
    IR_BASE_URL  when set, the UI/API tests run against an already-started instance instead
                 of starting copies (not used by the recorded review runs)
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the independent review verifier")
    parser.add_argument("--target", choices=["ref", "initial"], default=os.environ.get("IR_TARGET", "ref"))
    parser.add_argument("--keep", action="store_true", help="keep per-test working copies under IR_RUNS")
    parser.add_argument("--tests", nargs="*", default=None, help="optional pytest paths/expressions")
    parser.add_argument("--extra", nargs=argparse.REMAINDER, default=[], help="extra pytest args after --")
    args = parser.parse_args(argv)

    env = dict(os.environ)
    env["IR_TARGET"] = args.target
    env.setdefault("IR_BLACKBOX", str(HERE.parent / "blackbox"))
    env.setdefault("IR_PYTHON", sys.executable)
    env.setdefault("IR_RUNS", str(HERE / "runs"))
    if args.keep:
        env["IR_KEEP"] = "1"

    cmd = [sys.executable, "-m", "pytest", "-c", str(HERE / "pytest.ini"), "-v", "--tb=short", "--color=no"]
    if args.tests:
        cmd.extend(args.tests)
    cmd.extend(args.extra)
    print("IR_TARGET=%s IR_BLACKBOX=%s IR_RUNS=%s" % (env["IR_TARGET"], env["IR_BLACKBOX"], env["IR_RUNS"]), flush=True)
    proc = subprocess.run(cmd, cwd=str(HERE), env=env)
    print("pytest exit code: %d" % proc.returncode, flush=True)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
