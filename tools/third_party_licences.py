"""Writes THIRD-PARTY-LICENSES.txt: the licences of the parts packed in the exe.

Run it with the Python the exe is built with. Usage:
python tools/third_party_licences.py OUTPUT_FILE
"""
import importlib.metadata as metadata
import pathlib
import sys

PACKAGES = ["customtkinter", "darkdetect", "packaging", "requests", "urllib3", "idna",
            "charset-normalizer", "certifi", "pytz", "pyinstaller"]
LICENCE_NAMES = ("licen", "copying", "notice")

parts = ["Halachic Converter includes these parts made by other people. Each stays under its own\n"
         "licence, given below. CustomTkinter also brings the Roboto font (Apache License 2.0, the\n"
         "same licence text as under requests).\n"
         "Requests: Copyright 2019 Kenneth Reitz.\n"
         "The source code of certifi (MPL 2.0) is at https://github.com/certifi/python-certifi.\n"]


def add(title, text):
    parts.append("=" * 80 + f"\n{title}\n" + "=" * 80 + "\n\n" + text.strip() + "\n")


# Python's own file covers some of the libraries that come with it; python_parts.txt has the rest
python_folder = pathlib.Path(sys.base_prefix)
add(f"Python {sys.version.split()[0]}", (python_folder / "LICENSE.txt").read_text(encoding="utf-8"))
add("Other libraries that come with Python",
    (pathlib.Path(__file__).parent / "python_parts.txt").read_text(encoding="utf-8"))
for terms in sorted(python_folder.glob("tcl/**/license.terms")):
    add(f"Tcl/Tk ({terms.parent.name})", terms.read_text(encoding="utf-8", errors="replace"))

for name in PACKAGES:
    package = metadata.distribution(name)
    files = [f for f in package.files or []
             if ".dist-info" in str(f) and any(word in f.name.lower() for word in LICENCE_NAMES)]
    if not files:
        sys.exit(f"No licence file found for {name}")
    for file in files:
        add(f"{name} {package.version} ({file.name})",
            pathlib.Path(file.locate()).read_text(encoding="utf-8", errors="replace"))

pathlib.Path(sys.argv[1]).write_text("\n\n".join(parts), encoding="utf-8")
print(f"{sys.argv[1]}: {len(parts) - 1} licences")
