"""Build the program and its installer for the system this runs on:  python packaging/build.py
Needs: pip install -r requirements.txt pyinstaller. Windows also needs Inno Setup 6, Linux dpkg-deb."""
import os, platform, plistlib, shutil, subprocess, sys, tarfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT, BUILD, DIST = HERE.parent, HERE.parent / "build", HERE.parent / "dist"
VERSION = (ROOT / "VERSION").read_text().strip()
ARCH = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "AMD64": "x64"}[platform.machine()]


def run(*c, **k):
    print("+", *c, flush=True)
    subprocess.run([str(x) for x in c], check=True, **k)


def icon():
    from PIL import Image, ImageDraw
    n = 1024                                             # the same folder with a tick as web/icon.svg
    im = Image.new("RGBA", (n, n))
    d = ImageDraw.Draw(im)
    s = lambda *v: [x * n / 32 for x in v]
    d.rounded_rectangle(s(3, 5, 15, 20), n * 3 / 32, "#1f5f54")
    d.polygon(s(11, 5, 13, 5, 16, 9, 16, 12, 11, 12), "#1f5f54")
    d.rounded_rectangle(s(3, 9, 29, 27), n * 3 / 32, "#1f5f54")
    d.line(s(10, 18, 14, 22, 22, 14), "#ffffff", n * 3 // 32, joint="curve")
    for x, y in ((10, 18), (22, 14)):
        d.ellipse(s(x - 1.5, y - 1.5, x + 1.5, y + 1.5), "#ffffff")
    im.save(BUILD / "icon.png")
    im.save(BUILD / "icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (256, 256)])


def mac():
    work = BUILD / "pkg"
    shutil.rmtree(work, ignore_errors=True)
    (work / "root").mkdir(parents=True)
    run("ditto", DIST / "Steuermappe.app", work / "root/Steuermappe.app")
    # not relocatable: otherwise the installer updates any other copy it finds instead of the one in Applications
    (work / "parts.plist").write_bytes(plistlib.dumps([{"RootRelativeBundlePath": "Steuermappe.app", "BundleIsRelocatable": False, "BundleIsVersionChecked": False, "BundleHasStrictIdentifier": True, "BundleOverwriteAction": "upgrade"}]))
    run("pkgbuild", "--root", work / "root", "--component-plist", work / "parts.plist", "--identifier", "io.github.shebin-nginx.steuermappe", "--version", VERSION, "--install-location", "/Applications", work / "app.pkg")
    host = {"arm64": "arm64", "x64": "x86_64"}[ARCH]
    (work / "distribution.xml").write_text(f"""<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
  <title>Steuermappe {VERSION}</title>
  <options customize="never" require-scripts="false" hostArchitectures="{host}"/>
  <domains enable_anywhere="false" enable_currentUserHome="true" enable_localSystem="true"/>
  <volume-check><allowed-os-versions><os-version min="12.0"/></allowed-os-versions></volume-check>
  <choices-outline><line choice="app"/></choices-outline>
  <choice id="app" title="Steuermappe"><pkg-ref id="io.github.shebin-nginx.steuermappe"/></choice>
  <pkg-ref id="io.github.shebin-nginx.steuermappe" version="{VERSION}">app.pkg</pkg-ref>
</installer-gui-script>
""")
    out = DIST / f"Steuermappe-{VERSION}-mac-{'apple-silicon' if ARCH == 'arm64' else 'intel'}.pkg"
    sign = ["--sign", os.environ["MAC_INSTALLER_ID"]] if os.environ.get("MAC_INSTALLER_ID") else []
    run("productbuild", "--distribution", work / "distribution.xml", "--package-path", work, *sign, out)
    return [out]


def windows():
    iscc = shutil.which("iscc") or next((str(p) for v in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA") if os.environ.get(v)
                                         for p in Path(os.environ[v]).glob("**/Inno Setup 6/ISCC.exe" if v == "LOCALAPPDATA" else "Inno Setup 6/ISCC.exe")), None)
    if not iscc:
        sys.exit("Inno Setup 6 is missing: https://jrsoftware.org/isinfo.php")
    run(iscc, f"/DVersion={VERSION}", HERE / "windows.iss")
    return [DIST / f"Steuermappe-{VERSION}-windows-setup.exe"]


def linux():
    deb_arch = {"x64": "amd64", "arm64": "arm64"}[ARCH]
    root = BUILD / "deb"
    shutil.rmtree(root, ignore_errors=True)
    shutil.copytree(DIST / "Steuermappe", root / "opt/steuermappe", symlinks=True)
    for d in ("DEBIAN", "usr/bin", "usr/share/applications", "usr/share/icons/hicolor/256x256/apps"):
        (root / d).mkdir(parents=True)
    from PIL import Image
    Image.open(BUILD / "icon.png").resize((256, 256)).save(root / "usr/share/icons/hicolor/256x256/apps/steuermappe.png")
    (root / "usr/bin/steuermappe").symlink_to("/opt/steuermappe/steuermappe")
    (root / "usr/share/applications/steuermappe.desktop").write_text("[Desktop Entry]\nType=Application\nName=Steuermappe\nComment=German income tax helper\nExec=/opt/steuermappe/steuermappe\nIcon=steuermappe\nTerminal=false\nCategories=Office;Finance;\n")
    size = sum(p.stat().st_size for p in root.rglob("*") if p.is_file() and not p.is_symlink()) // 1024
    (root / "DEBIAN/control").write_text(f"Package: steuermappe\nVersion: {VERSION}\nArchitecture: {deb_arch}\nMaintainer: Steuermappe <https://github.com/shebin-nginx/german-tax-individual>\nInstalled-Size: {size}\nDepends: libc6, xdg-utils\nRecommends: zenity | kdialog, tesseract-ocr, tesseract-ocr-deu\nSection: misc\nPriority: optional\nDescription: German income tax helper\n Sorts tax papers by year, reads them with the AI you choose and estimates the tax.\n")
    deb, tgz = DIST / f"steuermappe_{VERSION}_{deb_arch}.deb", DIST / f"Steuermappe-{VERSION}-linux-{ARCH}.tar.gz"
    run("dpkg-deb", "--root-owner-group", "--build", root, deb)
    with tarfile.open(tgz, "w:gz") as t:
        t.add(DIST / "Steuermappe", "Steuermappe")
    return [deb, tgz]


if __name__ == "__main__":
    BUILD.mkdir(exist_ok=True)
    icon()
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--distpath", DIST, "--workpath", BUILD / "work", HERE / "steuermappe.spec", env={**os.environ, "STEUERMAPPE_VERSION": VERSION})
    for p in {"darwin": mac, "win32": windows, "linux": linux}[sys.platform]():
        print(p, f"{p.stat().st_size / 1e6:.1f} MB")
