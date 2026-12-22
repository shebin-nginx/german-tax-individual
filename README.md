# Steuermappe

A German income tax helper that runs on this Mac. Choose a folder of tax papers and a year (2022 to 2026).
It reads the papers, asks what is missing, estimates the refund, and produces a sheet to type into ELSTER.

## Start
Double-click `Steuermappe.command`, or run `python3 -m steuermappe` here. Nothing to install: it uses Python,
plus `pdftotext`, `pdftoppm` and `tesseract`, which are already on this Mac.

Try it with invented papers first: `python3 tests/make_sample.py /tmp/sample-tax`, then choose that folder.

## How it works
| Step | Who does it |
|---|---|
| Read documents, name the amounts | AI runtime: Claude CLI, Codex CLI or Ollama (`runtimes.py`) |
| Check that each amount really appears in the file text | code (`documents.py`) |
| Accept or reject every amount | you |
| Work out what is missing, find savings | rules in code (`gaps.py`) |
| Calculate the tax | code (`engine.py`, yearly amounts in `params.py`) |
| Type into ELSTER and send | you |

The AI never calculates tax and never decides what counts.

## Privacy
- Claude and Codex are cloud services: the content of the documents is sent to Anthropic or OpenAI. Ollama stays on this Mac.
- Claude runs without shell, web, settings or plugins, and sees only a temporary folder with the page images.
- Answers and extracted amounts are in `~/Library/Application Support/Steuermappe`, readable only by you. Delete that folder to erase everything.
- The tax folder is only read. The server listens on 127.0.0.1 and needs the key in the start link.

## Not calculated (the app says so when it applies)
Severance one-fifth rule, pensions, Riester check, income abroad, rental property abroad, business accounts (EÜR, VAT,
trade tax), loss carry-back and carry-forward, the income-based limit for support payments (Opfergrenze),
special church fee (besonderes Kirchgeld), foreign meal allowances.

## A new tax year
Add the year to every table in `params.py` from the published law, note the source in `docs/SOURCES.md`, run
`python3 -m unittest discover -s tests`. A year that is not in the tables is refused.
