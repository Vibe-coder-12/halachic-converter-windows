# Halachic Converter for Windows

Converts halachic measures and coins, with the opinions side by side, in English and Hebrew.
Coins are also valued at the current silver price. Written in Python with CustomTkinter.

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

**Caution:** this program has not been legally checked. The author does not know whether any part
of it, or the information and online services it uses, infringes anyone's copyright or other
rights, and makes no promise that it doesn't. You use it at your own risk. If you think something
here infringes your rights, please write to Kaplin.Halachic.Converter@outlook.com.

Libraries and fonts made by other people stay under their own licences. They are listed in
`THIRD-PARTY-LICENSES.txt` on the
[release page](https://github.com/Vibe-coder-12/halachic-converter-windows/releases/tag/exe-latest).
