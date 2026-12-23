# Halachic Converter for Windows

Converts halachic measures and coins into modern units, with the opinions side by side, in English
and Hebrew. It is a small Windows program that opens in its own window.

## What it does

- **Length, area, volume and weight:** choose a unit, such as an amah, tefach, reviis, beis seoh or
  dinnar, type an amount, and see it in metric or imperial units.
- **Several opinions together:** lengths, areas and volumes are shown according to R' Chaim Noeh and
  the Chazon Ish. One switch adds the Rambam (R' Beinish), Igros Moishe, Noda Beyehuda and Chasam
  Sofer. Weights and coins follow Rashi, the Rif or the accepted shiur.
- **Coins:** see how much silver is in a coin, from a perutah to a kikar, and what it is worth at the
  current silver price in pounds, dollars, euros or shekels.
- **Halachic equivalents:** see how the chosen unit compares with the other halachic units.
- **Converter:** convert in either direction, from halachic to modern units or back, or between two
  units of the same kind.
- **Calculator:** click any number in a result to copy it or send it to the built-in calculator,
  which keeps a history.
- **Hebrew names:** one switch shows the halachic units and opinions in Hebrew.

It remembers the tab and choices you last used. It uses the internet only to get the silver price and
exchange rates, and uses the last saved prices when there is no connection.

## Download

[HalachicConverter.exe](https://github.com/Vibe-coder-12/halachic-converter-windows/releases/download/exe-latest/HalachicConverter.exe)
(Windows 10 or 11, 64-bit). It is one file and needs no installing.

The program isn't signed, so Windows may say "Windows protected your PC". To open it, press
**More info**, then **Run anyway**. It is built by GitHub from the code on this page, and the
[release page](https://github.com/Vibe-coder-12/halachic-converter-windows/releases/tag/exe-latest)
shows its SHA-256, so you can check your copy.

There is also an [Android version](https://github.com/Vibe-coder-12/halachic-converter).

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
