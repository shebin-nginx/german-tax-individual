"""Try an installed Steuermappe without AI:  python packaging/smoke.py <program>
Uses invented papers in a temporary folder. Only the standard library, so it tests the program and not this Python."""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request, zipfile
from pathlib import Path

HEIC = "AAAAJGZ0eXBoZWljAAAAAG1pZjFNaVBybWlhZk1pSEJoZWljAAABhW1ldGEAAAAAAAAAIWhkbHIAAAAAAAAAAHBpY3QAAAAAAAAAAAAAAAAAAAAAJGRpbmYAAAAcZHJlZgAAAAAAAAABAAAADHVybCAAAAABAAAADnBpdG0AAAAAAAEAAAAjaWluZgAAAAAAAQAAABVpbmZlAgAAAAABAABodmMxAAAAAOVpcHJwAAAAxGlwY28AAAATY29scm5jbHgAAgACAAaAAAAADGNsbGkAywBAAAAAFGlzcGUAAAAAAAAAQAAAAEAAAAAJaXJvdAAAAAAQcGl4aQAAAAADCAgIAAAAcGh2Y0MBA3AAAACwAAAAAAAe8AD8/fj4AAALA6AAAQAXQAEMAf//A3AAAAMAsAAAAwAAAwAecCShAAEAIkIBAQNwAAADALAAAAMAAAMAHqAUIEHBj4h7kWVTcCAgYAiiAAEACUQBwGFyyERTZAAAABlpcG1hAAAAAAAAAAEAAQaBAgMFhoQAAAAeaWxvYwAAAABEAAABAAEAAAABAAABuQAAACwAAAABbWRhdAAAAAAAAAA8AAAAKCgBr6LqRoF8xf6hDf+5//07j7Da//7k/P4QW+tU/p/9Pm4HCZqbVH4="


def pdf(*lines):
    body = b"BT /F1 12 Tf 60 760 Td 16 TL " + b" ".join(b"(" + x.encode("latin1").replace(b"(", b"\\(").replace(b")", b"\\)") + b") Tj T*" for x in lines) + b" ET"
    objs = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>", b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
            b"<</Length %d>>stream\n%s\nendstream" % (len(body), body), b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>"]
    out, at = b"%PDF-1.4\n", []
    for n, o in enumerate(objs, 1):
        at.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (n, o)
    x = len(out)
    return out + b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % a for a in at) + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % x


def docx(path, text):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("word/document.xml", f'<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p></w:body></w:document>')


def main(program):
    env = dict(os.environ)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        t = Path(t).resolve()
        env["STEUERMAPPE_HOME"] = str(t / "home")
        kinds, papers = t / "kinds", t / "Meine Papiere"
        kinds.mkdir(), papers.mkdir()
        (kinds / "a.pdf").write_bytes(pdf("Rechnung vom 03.11.2025", "Betrag 1.840,50 EUR"))
        (kinds / "b.heic").write_bytes(base64.b64decode(HEIC))
        docx(kinds / "c.docx", "Fachbuch 49,90 EUR")
        subprocess.run([program, "--selftest", str(kinds)], env=env, timeout=120, check=True)
        r = json.loads((kinds / "result.json").read_text("utf8"))
        print(r)
        assert "1.840,50" in r["a.pdf"]["text"] and r["b.heic"]["images"] == 1 and "49,90" in r["c.docx"]["text"], r

        (papers / "scan1.pdf").write_bytes(pdf("Ausdruck der elektronischen Lohnsteuerbescheinigung f\u00fcr 2024", "Arbeitnehmer: Max Beispiel", "3. Bruttoarbeitslohn 50.000,00"))
        (papers / "B\u00fccher.txt").write_text("Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR\n", "utf8")
        p = subprocess.Popen([program, "--no-browser", "--port", "0"], env=env)
        try:
            run = t / "home/running.json"
            for _ in range(240):
                if run.exists() or p.poll() is not None:
                    break
                time.sleep(0.25)
            x = json.loads(run.read_text("utf8"))
            base = f"http://127.0.0.1:{x['port']}"
            o = urllib.request.build_opener(urllib.request.HTTPCookieProcessor())
            assert b"Steuermappe" in o.open(f"{base}/?key={x['key']}", timeout=30).read()

            def api(name, **b):
                q = urllib.request.Request(f"{base}/api/{name}", json.dumps(b).encode(), {"Content-Type": "application/json", "Origin": base})
                return json.load(o.open(q, timeout=60))
            s = api("start")
            print("years", s["years"], "app", s["app"], [(r["id"], r["ready"]) for r in s["runtimes"]])
            assert 2025 in s["years"] and s["app"]
            v = api("open", folder=str(papers))
            while v["job"]["running"]:
                time.sleep(0.2)
                v = api("folder", id=v["id"])
            assert {y["year"]: y["files"] for y in v["years"]} == {2024: 1, 2025: 1}, v
            v = api("sort", id=v["id"])
            names = sorted(str(f.relative_to(papers)).replace(os.sep, "/") for f in papers.rglob("*") if f.is_file())
            print(names)
            assert names == ["2024/1_wages/scan1.pdf", "2025/8_work-and-study/B\u00fccher.txt"], names
            api("unsort", id=v["id"])
            assert (papers / "scan1.pdf").exists() and not (papers / "2024").exists()
            c = api("case", id=v["id"], year=2025)["case"]
            c = api("fact", id=c["id"], fact={"cat": "wage_gross", "amount": "50000", "person": "A", "date": "2025-12-31", "vendor": "test"})
            print("tax on 50,000 EUR in 2025:", c["result"]["total_tax"])
            assert api("rules", year=2025)["ready"]
            api("quit")
            assert p.wait(30) == 0 and not run.exists()
        finally:
            if p.poll() is None:
                p.kill()
    print("OK")


if __name__ == "__main__":
    main(sys.argv[1])
