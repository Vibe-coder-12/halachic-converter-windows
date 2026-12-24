# Halachic Converter for Windows

A small Windows program that turns the measures and coins of the Torah and Chazal into modern ones, and
shows what each amount comes to according to the different opinions, side by side.

For example: how many centimetres is an amah according to R' Chaim Noeh and the Chazon Ish? How
much is a reviis in millilitres? What is a perutah worth in pounds today?

## Download

| | Program | Download |
|---|---|---|
| <img src="icon.png" width="56" alt="The Halachic Converter icon"> | **Halachic Converter** for Windows 10 or 11 (64-bit) | [HalachicConverter.exe](https://github.com/Vibe-coder-12/halachic-converter-windows/releases/download/exe-latest/HalachicConverter.exe) |

It is one file and needs no installing: download it and open it. To update, download it again and
replace the old file.

The program isn't signed, so Windows may say "Windows protected your PC". To open it, press
**More info**, then **Run anyway**. It is built by GitHub from the code on this page, and the
[release page](https://github.com/Vibe-coder-12/halachic-converter-windows/releases/tag/exe-latest)
shows its SHA-256, so you can check your copy.

There is also an [Android version](https://github.com/Vibe-coder-12/halachic-converter), which gives the same answers.

## What it does

| Tab | What it converts |
|---|---|
| **Length** | Etzba, tefach, zeres, amah, kaneh, ris, mil, parsa |
| **Volume** | Kurtuv, beitzoh, reviis, log, kav, omer, hin, seoh, eifoh, lesech, cur and more |
| **Area** | Amah squared, beis rova, beis kav, beis seoh, up to beis cur |
| **Weight** | Dinnar/zuz, tartimar, moneh, kikar, kanter |
| **Coins** | From a perutah to a kikar shel kodesh: the weight in silver, and what that silver is worth today in pounds, dollars, euros or shekels |
| **Converter** | Any unit into another of the same kind, halachic or modern, in either direction |
| **Calculator** | An ordinary calculator. Click any number in a result to copy it or send it here |

## Opinions

- **Length, volume and area:** R' Chaim Noeh and the Chazon Ish are always shown. "All opinions"
  adds the Rambam (R' Beinish), Igros Moishe, Noda Beyehuda and Chasam Sofer.
- **Weight and coins:** Rashi, the Rif and the accepted shiur.

## Good to know

- Results are in metric, with an Imperial switch for inches, feet, pounds and so on (US measures
  for volume).
- One switch, עברית, changes the names of the units and opinions to Hebrew.
- It opens with the tab and choices you last used.
- Everything works without internet except downloading new silver prices and exchange rates. With
  no connection, the last saved price is used.
- The program is for learning and general information. For a halachic decision, ask a Rav.

## What is in this repository

| File or folder | What it is |
|---|---|
| `halachic_converter.py` | The window (Python, CustomTkinter) |
| `halachic_core.py` | The measures, opinions, calculations, Hebrew names and silver prices |
| `app.ico`, `icon.png` | The program's icon, and a copy for this page |
| `requirements.txt` | The Python libraries it needs |
| `tests/` | The automatic checks: `test_app.py`. `version_1.py` is the first version, kept to compare the answers with |
| `tools/` | Collects the licences of the parts made by others |
| `Halachic Converter.spec`, `.github/workflows/` | How GitHub builds the exe |
| `CLAUDE.md` | Detailed technical notes for working on the code |
| `LICENSE` | The licence |

## Run it from the code

With Python 3.13 on Windows:

    pip install -r requirements.txt
    python halachic_converter.py

To test it: `python tests/test_app.py`. To build the exe:
`pyinstaller --noconfirm --clean "Halachic Converter.spec"`.

## Copyright

Copyright (C) 2026 Vibe-coder-12. All rights reserved.

You may download the finished program and run it for your own personal use, free of charge. The
code is here to be read; it may not be copied, changed, shared or reused without written
permission. The full terms are in [LICENSE](LICENSE).

Libraries and fonts made by other people stay under their own licences. They are listed in
`THIRD-PARTY-LICENSES.txt` on the
[release page](https://github.com/Vibe-coder-12/halachic-converter-windows/releases/tag/exe-latest).
