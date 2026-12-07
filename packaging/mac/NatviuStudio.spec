# PyInstaller recipe for the Mac program (Natviu Studio.app). Build with packaging/mac/build.sh.
# Apple silicon only: torch no longer ships for Intel Macs.
import sys
from pathlib import Path
from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from studio import __version__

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
          + ["webview.platforms.cocoa"])

a = Analysis([str(ROOT / "packaging" / "launcher.py")], pathex=[str(ROOT)], datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "matplotlib.tests", "IPython", "pytest"],
             noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Natviu Studio", console=False,
          target_arch="arm64", codesign_identity=None, entitlements_file=None)
coll = COLLECT(exe, a.binaries, a.datas, name="Natviu Studio")
app = BUNDLE(coll, name="Natviu Studio.app", icon=str(ROOT / "packaging" / "mac" / "NatviuStudio.icns"),
             bundle_identifier="org.natviu.studio",
             info_plist={
                 "CFBundleDisplayName": "Natviu Studio",
                 "CFBundleShortVersionString": __version__,
                 "CFBundleVersion": __version__,
                 "LSMinimumSystemVersion": "12.0",
                 "NSHighResolutionCapable": True,
                 "LSApplicationCategoryType": "public.app-category.photography",
                 "NSDesktopFolderUsageDescription": "To put the Natviu Studio shortcut on the desktop.",
                 "NSRemovableVolumesUsageDescription": "To read and organise the photos on your external drive.",
                 "NSDocumentsFolderUsageDescription": "To read and organise your photos.",
                 "NSDownloadsFolderUsageDescription": "To read the eBird export (MyEBirdData.csv).",
                 "NSLocalNetworkUsageDescription": "To show the review on your tablet, on the same Wi-Fi.",
             })
