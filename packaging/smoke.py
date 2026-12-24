"""Try an installed Steuermappe without AI:  python packaging/smoke.py <program> [Windows setup file]
With the setup file, it is also updated and removed while it is running. Uses invented papers in a temporary folder. Only the standard library, so it tests the program and not this Python."""
import base64, json, os, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tests"))
from papers import HEIC, docx, pdf


def begin(program, home):
    """-> (the started program, how to reach it)"""
    p, run = subprocess.Popen([program, "--no-browser", "--port", "0"], env={**os.environ, "STEUERMAPPE_HOME": str(home)}), home / "running.json"
    for _ in range(240):
        if run.exists() or p.poll() is not None:
            break
        time.sleep(0.25)
    return p, json.loads(run.read_text("utf8"))


def while_running(program, setup):
    """Windows cannot replace or delete the files of a running program."""
    place, quiet = Path(program).parent, ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        for n, step in enumerate(([setup, *quiet, f"/DIR={place}", f"/LOG={t}\\log.txt"], [str(place / "unins000.exe"), *quiet])):
            p, _ = begin(program, Path(t) / str(n))
            try:
                code = subprocess.run(step, timeout=300).returncode
                if n == 0 and (code or p.poll() is None):
                    print("\n".join(Path(t, "log.txt").read_text("utf8", "replace").splitlines()[-25:]))
                assert code == 0 and p.wait(20) is not None, (step[0], code)
            finally:
                if p.poll() is None:
                    p.kill()
            if n == 0:
                main(program)                   # the updated copy works
        for _ in range(40):
            if not Path(program).exists():
                break
            time.sleep(0.25)
        assert not Path(program).exists(), "not removed"
    print("OK: updated and removed while running")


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
        assert set(range(2018, 2028)) <= set(r["rules"]) and r["law"], r
        assert "1.840,50" in r["a.pdf"]["text"] and r["b.heic"]["images"] == 1 and "49,90" in r["c.docx"]["text"], r

        (papers / "scan1.pdf").write_bytes(pdf("Ausdruck der elektronischen Lohnsteuerbescheinigung f\u00fcr 2024", "Arbeitnehmer: Max Beispiel", "3. Bruttoarbeitslohn 50.000,00"))
        (papers / "B\u00fccher.txt").write_text("Rechnung vom 03.11.2025\nFachliteratur 49,90 EUR\n", "utf8")
        run = t / "home/running.json"
        p, x = begin(program, t / "home")
        try:
            base = f"http://127.0.0.1:{x['port']}"
            o = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            assert b"Steuermappe" in o.open(base, timeout=30).read()

            def api(name, **b):
                q = urllib.request.Request(f"{base}/api/{name}", json.dumps(b).encode(), {"Content-Type": "application/json", "Origin": base, "X-Key": x["key"]})
                return json.load(o.open(q, timeout=60))
            s = api("start")
            print("years", s["years"], "app", s["app"], [(r["id"], r["ready"]) for r in s["runtimes"]])
            assert 2025 in s["years"] and s["app"]
            v = api("open", folder=str(papers))
            while v["job"]["running"]:
                time.sleep(0.2)
                v = api("folder", id=v["id"])
            assert {y["year"]: y["files"] for y in v["years"]} == {2024: 1, 2025: 1}, v
            api("language", lang="de")
            assert "Lohn und Gehalt" in str(api("folder", id=v["id"])["groups"]) and b"Lohn und Gehalt" in o.open(base + "/de.json", timeout=30).read()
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
    if sys.argv[2:]:
        while_running(*sys.argv[1:3])
