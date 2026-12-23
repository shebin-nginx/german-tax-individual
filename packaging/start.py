"""Start of the installed program (see build.py)."""
import os, sys

if sys.stdout is None or sys.stderr is None:            # Windows program without a console
    sys.stdout = sys.stderr = open(os.devnull, "w")
for k in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):      # ours, not for the programs we start (browser, AI, tesseract)
    old = os.environ.pop(k + "_ORIG", None)
    os.environ.pop(k, None)
    if old:
        os.environ[k] = old


def certificates():
    """The bundled Python knows no system certificates, so certifi's list is added."""
    import ssl, urllib.request, certifi
    c = ssl.create_default_context()
    c.load_verify_locations(certifi.where())
    urllib.request.install_opener(urllib.request.build_opener(urllib.request.HTTPSHandler(context=c)))


def selftest(folder):
    """Used by smoke.py: can this build open every kind of file?"""
    import json, pathlib, tempfile
    from steuermappe import documents, lawtext, rulebook
    out = {"rules": rulebook.years(), "law": [p.name for p in lawtext.dirs()[0].glob("*.gz")]}
    with tempfile.TemporaryDirectory() as w:
        for p in sorted(pathlib.Path(folder).iterdir()):
            try:
                r = documents.read(p, w)
                out[p.name] = {"text": r["text"][:200], "images": len(r["images"])}
            except Exception as e:
                out[p.name] = {"error": f"{type(e).__name__}: {e}"}
    pathlib.Path(folder, "result.json").write_text(json.dumps(out), "utf8")


certificates()
if sys.argv[1:2] == ["--selftest"]:
    selftest(sys.argv[2])
else:
    from steuermappe.server import main
    main(app=True)
