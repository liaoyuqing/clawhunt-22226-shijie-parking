from __future__ import annotations

import argparse
import shutil
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description="Apply the reference solution over a copy of the initial workspace")
    parser.add_argument(
        "--workspace",
        default=str(Path(__file__).resolve().parents[1] / "workspace" / "shijie_parking"),
        help="path to the initial workspace directory (shijie_parking)",
    )
    parser.add_argument("--files", default=str(Path(__file__).resolve().parent / "files"))
    args = parser.parse_args()
    files_dir = Path(args.files).resolve()
    workspace = Path(args.workspace).resolve()
    if not (workspace / "api").is_dir():
        raise SystemExit("workspace does not look like the initial shijie_parking project: " + str(workspace))
    copied = []
    for source in sorted(files_dir.rglob("*")):
        if source.is_dir():
            continue
        relative = source.relative_to(files_dir)
        if "__pycache__" in relative.parts or source.suffix in (".pyc", ".pyo"):
            continue
        target = workspace / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        copied.append(relative.as_posix())
    print("applied " + str(len(copied)) + " files")
    for relative in copied:
        print("  " + relative)


if __name__ == "__main__":
    main()
