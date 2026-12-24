#!/usr/bin/env python3
"""Makes dist/cube-hub-<version>-linux.tar.gz, the archive given in the releases: the committed
Linux files plus the cube's images, already made. Needs git and python3-pillow.

    python3 tools/make_archive.py 1.0.0"""
import io
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PARTS = ("LICENSE", "README.md", "install.sh", "uninstall.sh", "cubehub", "hook", "extension", "resources/icon.png")


def main():
    version = sys.argv[1]
    name = f"cube-hub-{version}"
    if not (ROOT / "resources/frames/card").is_dir():
        subprocess.run([sys.executable, ROOT / "tools/make_frames.py"], check=True)
    (ROOT / "dist").mkdir(exist_ok=True)
    # From git: right line endings and permissions, whatever the computer.
    committed = subprocess.run(["git", "-c", "core.autocrlf=false", "archive", "--format=tar", "HEAD", *PARTS],
                               cwd=ROOT, check=True, capture_output=True).stdout
    target = ROOT / "dist" / f"{name}-linux.tar.gz"
    with tarfile.open(target, "w:gz") as out, tarfile.open(fileobj=io.BytesIO(committed)) as source:
        for member in source:
            data = source.extractfile(member) if member.isfile() else None
            member.name = f"{name}/{member.name}"
            member.mode = 0o755 if member.isdir() or member.mode & 0o100 else 0o644
            member.pax_headers = {}
            out.addfile(member, data)
        for file in sorted((ROOT / "resources/frames").rglob("*")):
            info = tarfile.TarInfo(f"{name}/{file.relative_to(ROOT).as_posix()}")
            info.mode, info.mtime = 0o644, int(file.stat().st_mtime)
            if file.is_dir():
                info.type, info.mode = tarfile.DIRTYPE, 0o755
                out.addfile(info)
            else:
                info.size = file.stat().st_size
                with file.open("rb") as data:
                    out.addfile(info, data)
    print(target)


if __name__ == "__main__":
    main()
