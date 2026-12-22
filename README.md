# Steuermappe

A German income tax helper that runs on your own computer (macOS, Windows, Linux). Choose a folder with tax papers of one or
many years. The app sorts them by year and kind, reads the years you tick with the AI you choose, asks what is missing,
estimates the tax and shows ways to save. It never files anything.

## Install
Installers are built and tried out by GitHub Actions for every change: open **Actions**, the newest green run, **Artifacts**.
They are not signed, so macOS and Windows warn at the first start (macOS: System Settings, Privacy & Security, Open Anyway).

From source: `pip install -r requirements.txt`, then `python3 -m steuermappe`. Build an installer: `python packaging/build.py`.

You also need one AI runtime: Claude CLI, Codex CLI (both cloud) or Ollama (local, much less reliable).

## How it works
| Step | Who does it |
|---|---|
| Find the tax year and kind of every paper | code on your computer (`sorter.py`); the AI only for unclear papers, if you ask |
| Move files into year folders | code, after you saw the list; can be undone, nothing is deleted |
| Read papers, name the amounts | the AI (`extract.py`, `runtimes.py`) |
| Check that each amount really stands in the paper | code |
| Accept or reject every amount | you |
| Work out what is missing and what could save tax | code (`gaps.py`) |
| Calculate the tax | code (`engine.py`) with the amounts in `rules/<year>.json` |

## Tax rules of a year
Rules are data, one file per year (2018 to 2027). The page **Tax rules** shows them and can look up the current and the next year:
code downloads the law from gesetze-im-internet.de, two AI readings must agree, and the quoted sentence and number must stand in
the law text. Bills that are not law yet are only shown. 2026 and 2027 carry the sentence and link of every amount; the files of
2018 to 2025 hold the amounts without quotes so far.

## Privacy
Claude and Codex are cloud services: the content of the papers you let them read is sent to Anthropic or OpenAI. Answers and amounts
stay in the app's data folder on your computer. The server listens on 127.0.0.1 only and needs the key in the start link.

## Not calculated (the app says so when it applies)
Riester check, income earned abroad, rental property abroad, business accounts, trade tax and VAT, loss carry-back, the income-based
limit for support payments (Opfergrenze), special church fee, foreign meal allowances. This is a calculation aid, not tax advice.

## Tests
`python3 -m unittest`, and `python packaging/smoke.py <program>` for an installed build. All papers in the tests are invented.
