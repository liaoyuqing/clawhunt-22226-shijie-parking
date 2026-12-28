"""Prepare a throwaway copy of the package, apply the reference solution and run the verifier.

Usage:
  python verifier/run_all.py                 # apply solution, seed, build web, run all tests
  python verifier/run_all.py --no-solution   # run against the initial workspace (reverse control)
  python verifier/run_all.py --skip-ui       # API tests only
"""

from __future__ import annotations

import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent


def loopback_origin(port: int) -> str:
    host = socket.inet_ntop(socket.AF_INET6, b"\x00" * 15 + b"\x01")
    return "http://[" + host + "]:" + str(port)


def run_step(title: str, command, cwd: Path, env: dict | None = None, shell: bool = False) -> int:
    print("\n=== " + title + " ===", flush=True)
    print("CMD: " + (command if isinstance(command, str) else " ".join(command)), flush=True)
    result = subprocess.run(
        command,
        cwd=str(cwd),
        env=env,
        shell=shell,
        text=True,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
    )
    output = (result.stdout or "") + (result.stderr or "")
    print(output.rstrip()[-6000:], flush=True)
    print("EXIT=" + str(result.returncode), flush=True)
    return result.returncode


def npm_command(args: list[str]) -> tuple[str, bool]:
    npm = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
    if os.name == "nt":
        return '"' + npm + '" ' + " ".join(args), True
    return npm + " " + " ".join(args), False


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-solution", action="store_true", help="do not apply the reference solution")
    parser.add_argument("--skip-ui", action="store_true", help="skip Playwright UI tests")
    parser.add_argument("--no-build", action="store_true", help="reuse an existing built web/dist")
    parser.add_argument("--work-dir", default=None)
    parser.add_argument("--keep", action="store_true", help="keep the temporary work directory")
    parser.add_argument("--only", default=None, help="pytest -k expression")
    args = parser.parse_args()

    work = Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(prefix="shijie-verify-"))
    work = work.resolve()
    if work.exists():
        shutil.rmtree(work)
    work.mkdir(parents=True)
    ws = work / "shijie_parking"

    def ignore(_dir, names):
        skip = {"node_modules", "runtime", "dist", "__pycache__", ".pytest_cache", ".venv", "venv"}
        return [name for name in names if name in skip or name.endswith(".db") or name.endswith(".pyc")]

    shutil.copytree(PACKAGE / "workspace" / "shijie_parking", ws, ignore=ignore)
    print("WORKDIR " + str(work), flush=True)

    if not args.no_solution:
        code = run_step(
            "apply reference solution",
            [sys.executable, str(PACKAGE / "solution" / "apply.py"), "--workspace", str(ws)],
            PACKAGE,
        )
        if code != 0:
            return code
    else:
        print("\n=== reverse control: initial workspace (solution not applied) ===", flush=True)

    data_dir = work / "seed-data"
    env = os.environ.copy()
    env.update(
        {
            "PYTHONPATH": str(ws / "api"),
            "SHIJIE_DATA_DIR": str(data_dir),
            "SHIJIE_GATEWAY_BASE_URL": loopback_origin(1),
        }
    )
    code = run_step(
        "seed (python -m app.seed)",
        [sys.executable, "-m", "app.seed"],
        ws / "api",
        env=env,
    )
    if code != 0:
        return code

    if args.skip_ui:
        web_ready = "0"
    elif args.no_build and (ws / "web" / "dist").exists():
        web_ready = "1"
    else:
        env_npm = os.environ.copy()
        for title, npm_args in (("npm ci", ["ci", "--no-audit", "--no-fund"]), ("npm run build", ["run", "build"])):
            cmd, shell = npm_command(npm_args)
            code = run_step(title, cmd, ws / "web", env=env_npm, shell=shell)
            if code != 0:
                return code
        web_ready = "1"

    test_env = os.environ.copy()
    test_env.update(
        {
            "SHIJIE_WS_DIR": str(ws),
            "SHIJIE_SEED_DATA": str(data_dir),
            "SHIJIE_WEB_READY": web_ready,
            "SHIJIE_SKIP_UI": "1" if args.skip_ui else "0",
            "SHIJIE_SCREENSHOT_DIR": str(PACKAGE / "verification" / "screenshots"),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
    )
    pytest_cmd = [sys.executable, "-m", "pytest", "-c", str(HERE / "pytest.ini"), "-q", "--rootdir", str(HERE)]
    if args.only:
        pytest_cmd += ["-k", args.only]
    result = subprocess.run(pytest_cmd, cwd=str(HERE), env=test_env, text=True)
    print("\nPYTEST_EXIT=" + str(result.returncode), flush=True)
    if not args.keep:
        shutil.rmtree(work, ignore_errors=True)
    else:
        print("kept work dir: " + str(work), flush=True)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
