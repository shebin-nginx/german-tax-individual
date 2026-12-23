# PyInstaller recipe for macOS, Windows and Linux. Started by build.py.
import os, sys
from PyInstaller.utils.hooks import collect_all, copy_metadata

ROOT = os.path.dirname(SPECPATH)
VERSION = os.environ["STEUERMAPPE_VERSION"]
datas = [(os.path.join(ROOT, "web"), "web"), (os.path.join(ROOT, "rules"), "rules"), (os.path.join(ROOT, "VERSION"), ".")]
binaries, hidden = [], []
for p in ("pypdfium2", "pypdfium2_raw", "pi_heif"):
    d, b, h = collect_all(p)
    datas += d; binaries += b; hidden += h
for p in ("pypdfium2", "pillow", "pi-heif", "certifi"):
    datas += copy_metadata(p)                            # holds the licences of the bundled libraries
a = Analysis([os.path.join(SPECPATH, "start.py")], pathex=[ROOT], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=["tkinter", "numpy", "setuptools", "pip"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Steuermappe" if sys.platform != "linux" else "steuermappe", console=sys.platform == "linux", icon=os.path.join(ROOT, "build", "icon.png"), upx=False)
out = COLLECT(exe, a.binaries, a.datas, name="Steuermappe", upx=False)
if sys.platform == "darwin":
    why = "Steuermappe reads the tax papers in the folder you choose."
    app = BUNDLE(out, name="Steuermappe.app", icon=os.path.join(ROOT, "build", "icon.png"), bundle_identifier="io.github.shebin-nginx.steuermappe", version=VERSION,
                 info_plist={"LSUIElement": True, "LSMinimumSystemVersion": "12.0", "NSHighResolutionCapable": True, "NSHumanReadableCopyright": "",
                             **{f"NS{k}UsageDescription": why for k in ("DesktopFolder", "DocumentsFolder", "DownloadsFolder", "RemovableVolumes", "NetworkVolumes")}})
