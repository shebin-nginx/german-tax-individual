# Steuermappe

A German income tax helper that runs on your own computer (macOS, Windows, Linux). Choose a folder with tax papers of one or
many years. The app sorts them by year and kind, reads the years you tick with the AI you choose, asks what is missing,
estimates the tax and shows ways to save. It never files anything.

The app speaks **English and German**: choose at the top of the first page or at the bottom of the menu, at any time.
*Die App gibt es auf Deutsch: einfach auf der ersten Seite oder unten im Menü „Deutsch“ wählen.*

## Install
Installers are built and tried out by GitHub Actions for every change: open **Actions**, the newest green run, **Artifacts**.
They are not signed, so macOS and Windows warn at the first start (macOS: System Settings, Privacy & Security, Open Anyway).

From source (Python 3.13 or newer): `pip install -r requirements.txt`, then `python3 -m steuermappe`. Build an installer: `python packaging/build.py`.

You also need one AI runtime: Claude CLI, Codex CLI (both cloud) or Ollama (local, much less reliable). Codex is not tested yet.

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

**Papers it reads:** PDF, photos, scans, Word (.docx), Excel (.xlsx), saved mails (.eml), CSV and text. Not read, and the page says so: PDFs with a
password (save a copy without it), files attached to a mail (save them in the folder), old .doc files, archives.

Your decisions stay with a paper when it is renamed, moved, saved again, put into another year or read by another AI. If its
amounts changed, or it is now in another year, the app asks you again.

What you paid counts in the year you paid it. A bill of December counts in December until a paper shows that it was paid in January.

**Languages:** the program thinks and stores in English and puts its texts into German on their way to the page (`lang.py`, `web/lang.js`,
table `web/de.json`). In German the AI is asked for German notes. These keep the language they were written in: notes of papers read before a
switch, and rules looked up by the AI. The folders on disk always have English names.

## Tax rules of a year
Rules are data, one file per year (2018 to 2027). Every amount carries its sentence of the law and a link to the official text
([sources](docs/SOURCES.md)). The page **Tax rules** shows them and what changed from the year before.

New rules: **Check the law now** looks up the current and the next year. The app also does this by itself before it reads papers, if the
rules were last checked before the year began or before it was over. Code downloads the law from gesetze-im-internet.de, two AI
readings must agree, and the quoted sentence and number must stand in the law text. Otherwise the old amount stays and is marked.
New reliefs are added only if they are a simple share with a maximum; you can switch each one off. Laws that are not in force yet are
only shown. An update can be undone.

## Privacy
Claude and Codex are cloud services: the content of the papers you let them read is sent to Anthropic or OpenAI. Answers and amounts
stay in the app's data folder on your computer. The server listens on 127.0.0.1 only and answers only to the page the app opened itself.

## Not calculated (the app says so when it applies)
Riester check, income earned abroad, rental property abroad, business accounts, trade tax and VAT, loss carry-back, the income-based
limit for support payments (Opfergrenze), special church fee, foreign meal allowances, the energy payment of 2022 (300 EUR). This is a
calculation aid, not tax advice.

## Tests
`python3 -m unittest`, and `python packaging/smoke.py <program>` for an installed build. All papers in the tests are invented.
