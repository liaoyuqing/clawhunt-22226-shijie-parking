from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply the CAS decision variant over a solution-applied workspace")
    parser.add_argument("--workspace", required=True)
    args = parser.parse_args()
    files_dir = Path(__file__).resolve().parent / "files"
    workspace = Path(args.workspace).resolve()
    copied = []
    for source in sorted(files_dir.rglob("*")):
        if source.is_dir() or "__pycache__" in source.parts or source.suffix in (".pyc", ".pyo"):
            continue
        relative = source.relative_to(files_dir)
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied.append(relative.as_posix())
    print("applied CAS variant files: " + ", ".join(copied))


if __name__ == "__main__":
    main()
