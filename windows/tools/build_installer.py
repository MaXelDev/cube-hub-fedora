"""Builds dist/CubeHub-Setup-<version>.exe, the installer given in the releases:

    .venv\\Scripts\\pip install pefile
    .venv\\Scripts\\python tools\\build_installer.py 1.0.0

It holds the app, its own Python (python.org's embeddable package) and its libraries, so nothing
has to be installed first. Inno Setup 6 is needed (winget install JRSoftware.InnoSetup)."""
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

import pefile

ROOT = Path(__file__).resolve().parent.parent
BUILD, DIST = ROOT / "build", ROOT / "dist"
APP = BUILD / "app"
SITE = APP / "runtime" / "Lib" / "site-packages"
PYTHON = "3.14.2"
PYTHON_SHA256 = "f05e28d161c6b15af64a7cb7f08b4a22b3a6b03eee71baee24ea557b3bdd5798"
PARTS = ("cubehub", "hook", "web", "resources")
FILES = ("CubeHub.pyw", "LICENSE", "THIRD-PARTY.md", "README.md", "tools/uninstall_cleanup.py")
# What the app imports, and Qt's plugins it uses. The rest of Qt is left out (half its size).
QT_MODULES = ("QtCore", "QtGui", "QtWidgets", "QtNetwork", "QtMultimedia", "QtWebChannel", "QtWebEngineCore",
              "QtWebEngineWidgets", "QtPrintSupport")
QT_PLUGINS = ("platforms", "styles", "imageformats", "iconengines", "multimedia", "networkinformation", "tls")


def python():
    archive = BUILD / f"python-{PYTHON}.zip"
    if not archive.exists():
        urllib.request.urlretrieve(f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip", archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != PYTHON_SHA256:
        sys.exit("Python's archive is not the expected one")
    with zipfile.ZipFile(archive) as z:
        z.extractall(APP / "runtime")
    # The folders Python looks in: its own, the libraries, and the app's.
    pth = next((APP / "runtime").glob("python*._pth"))
    pth.write_text(f"{pth.stem}.zip\n.\nLib\\site-packages\n..\n", encoding="utf-8")


def libraries():
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--only-binary=:all:",
                    "--python-version", PYTHON.rpartition(".")[0], "--platform", "win_amd64", "--target", SITE,
                    "-r", ROOT / "requirements.txt"], check=True)
    shutil.rmtree(SITE / "bin", ignore_errors=True)


def imports(file):
    pe = pefile.PE(file, fast_load=True)
    names = ("IMAGE_DIRECTORY_ENTRY_IMPORT", "IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT")
    pe.parse_data_directories([pefile.DIRECTORY_ENTRY[n] for n in names])
    found = [e.dll.decode().lower() for n in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT")
             for e in getattr(pe, n, [])]
    pe.close()
    return found


def slim_qt():
    qt = SITE / "PySide6"
    for folder in qt.iterdir():
        if folder.is_dir() and folder.name not in ("plugins", "resources", "translations", "support"):
            shutil.rmtree(folder)
    for folder in (qt / "plugins").iterdir():
        if folder.name not in QT_PLUGINS:
            shutil.rmtree(folder)
    for file in (qt / "translations").glob("*.qm"):
        if not file.stem.endswith(("_fr", "_en")):
            file.unlink()
    for file in (qt / "translations" / "qtwebengine_locales").glob("*"):
        if file.stem not in ("fr", "en-US"):
            file.unlink()
    for file in (qt / "resources").glob("*debug*"):
        file.unlink()
    libraries = {f.name.lower(): f for f in qt.glob("*.dll")}
    keep, todo = set(), [qt / f"{m}.pyd" for m in QT_MODULES] + [qt / "QtWebEngineProcess.exe"]
    todo += [*(qt / "plugins").rglob("*.dll"), *(SITE / "shiboken6").glob("*.pyd"), *(SITE / "shiboken6").glob("*.dll")]
    todo += [f for n, f in libraries.items() if not n.startswith("qt6")]   # ffmpeg, Visual C++, OpenGL…
    while todo:
        file = todo.pop()
        if file in keep:
            continue
        keep.add(file)
        todo += [libraries[n] for n in imports(file) if n in libraries]
    for file in qt.iterdir():
        if file.suffix in (".dll", ".pyd", ".exe", ".pyi", ".lib") and file not in keep:
            file.unlink()


def main():
    version = sys.argv[1]
    shutil.rmtree(APP, ignore_errors=True)
    APP.mkdir(parents=True)
    DIST.mkdir(exist_ok=True)
    python()
    libraries()
    slim_qt()
    for part in PARTS:
        shutil.copytree(ROOT / part, APP / part, ignore=shutil.ignore_patterns("__pycache__"))
    for file in FILES:
        shutil.copy2(ROOT / file, APP / Path(file).name)
    size = sum(f.stat().st_size for f in APP.rglob("*") if f.is_file())
    print(f"app: {size // 1_000_000} MB", flush=True)
    compilers = [Path(os.environ[v]) / p / "ISCC.exe" for v, p in (
        ("LOCALAPPDATA", "Programs/Inno Setup 6"), ("ProgramFiles(x86)", "Inno Setup 6"))]
    compiler = next(c for c in compilers if c.exists())
    subprocess.run([compiler, "/Qp", f"/DVersion={version}", f"/DApp={APP}", f"/O{DIST}", ROOT / "tools" / "installer.iss"],
                   check=True)


if __name__ == "__main__":
    main()
