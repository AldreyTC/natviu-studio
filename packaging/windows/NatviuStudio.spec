# PyInstaller recipe for the Windows program (folder "Natviu Studio" with Natviu Studio.exe).
# Built on GitHub Actions (.github/workflows/installers.yml); the installer is NatviuStudio.iss.
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent.parent
sys.path.insert(0, str(ROOT))

datas = [
    (str(ROOT / "rules"), "rules"),
    (str(ROOT / "studio" / "app" / "static"), "studio/app/static"),
    (str(ROOT / "studio" / "locales"), "studio/locales"),
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "packaging" / "claude" / "mcp-ready.txt"), "."),   # tells the Claude launcher --mcp works
]
datas += collect_data_files("open_clip")
datas += collect_data_files("ultralytics")
datas += collect_data_files("webview")

hidden = (collect_submodules("studio") + collect_submodules("uvicorn") + collect_submodules("mcp", filter=lambda n: not n.startswith("mcp.cli"))
          + ["webview.platforms.edgechromium", "webview.platforms.winforms", "clr"])

a = Analysis([str(ROOT / "packaging" / "launcher.py")], pathex=[str(ROOT)], datas=datas,
             hiddenimports=hidden, excludes=["matplotlib.tests", "IPython", "pytest"], noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Natviu Studio", console=False,
          icon=str(ROOT / "packaging" / "windows" / "NatviuStudio.ico"))
coll = COLLECT(exe, a.binaries, a.datas, name="Natviu Studio")
