"""Prepare the two black-box runtime copies used by the independent review verifier.

This helper only assembles runtime copies; it is not part of the independently
designed verifier (tests and expectations live in verifier/tests and were written
by reviewer-22226 without reading solution/ sources).

Usage (from the repository root):
    python independent-review/verifier/prepare_blackbox.py
    python independent-review/verifier/prepare_blackbox.py --blackbox <dir> --skip-build

It creates:
    <blackbox>/ref/shijie_parking      initial workspace + solution/apply.py + npm ci + npm run build
    <blackbox>/initial/shijie_parking  initial workspace + npm ci + npm run build

Environment: node/npm from PATH (Windows npm.cmd supported); Python 3.12 with the
application dependencies available in the interpreter running this script.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def npm_command(args: list[str]) -> tuple[str, bool]:
    npm = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
    if os.name == "nt":
        return '"' + npm + '" ' + " ".join(args), True
    return npm + " " + " ".join(args), False


def copy_workspace(dest: Path) -> None:
    if dest.exists():
        shutil.rmtree(dest)
    def ignore(_dir, names):
        skip = {"node_modules", "runtime", "dist", "__pycache__", ".pytest_cache", ".venv", "venv"}
        return [name for name in names if name in skip or name.endswith(".db") or name.endswith(".pyc")]
    shutil.copytree(REPO / "workspace" / "shijie_parking", dest, ignore=ignore)


def main() -> int:
    parser = argparse.ArgumentParser(description="Prepare ref and initial black-box copies")
    parser.add_argument("--blackbox", default=str(HERE.parent / "blackbox"))
    parser.add_argument("--skip-build", action="store_true", help="do not run npm ci / npm run build")
    args = parser.parse_args()
    blackbox = Path(args.blackbox).resolve()
    for target in ("ref", "initial"):
        dest = blackbox / target / "shijie_parking"
        copy_workspace(dest)
        if target == "ref":
            step = [sys.executable, str(REPO / "solution" / "apply.py"), "--workspace", str(dest)]
            print("apply solution:", subprocess.run(step).returncode, flush=True)
        if not args.skip_build:
            for npm_args in (["ci", "--no-audit", "--no-fund"], ["run", "build"]):
                cmd, shell = npm_command(npm_args)
                print(target, "npm", " ".join(npm_args), flush=True)
                code = subprocess.run(cmd, cwd=str(dest / "web"), shell=shell).returncode
                if code != 0:
                    print("npm step failed:", code)
                    return code
        print("prepared", target, dest, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
