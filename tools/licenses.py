"""Collect the licenses of everything bundled in the executable.

Usage: python tools/licenses.py OUTPUT
"""

import sys
from importlib.metadata import distribution
from pathlib import Path

# PyInstaller contributes the bootloader. Pillow's file covers its own libraries.
PACKAGES = ("customtkinter", "darkdetect", "packaging", "pillow", "pyinstaller")


def package_licenses(name):
    package = distribution(name)
    texts = [path.read_text(encoding="utf-8") for path in package.files or ()
             if ".dist-info" in str(path) and path.name.upper().startswith(("LICENSE", "COPYING"))]
    if not texts:
        raise SystemExit(f"Licença não encontrada: {name}")
    return f"{package.metadata['Name']} {package.version}", "\n\n".join(texts)


def python_license():
    # On Windows this file also covers Tcl/Tk, OpenSSL and the other bundled libraries.
    for folder in (sys.base_prefix, Path(sys.base_prefix, "lib", f"python{sys.version_info[0]}.{sys.version_info[1]}")):
        path = Path(folder, "LICENSE.txt")
        if path.is_file():
            return f"Python {sys.version.split()[0]}", path.read_text(encoding="utf-8")
    raise SystemExit("Licença do Python não encontrada")


def main(output):
    sections = [python_license(), *map(package_licenses, PACKAGES)]
    header = ("Yeelight Control bundles the software below. Each part keeps its own license.\n"
              "The Roboto fonts shipped with customtkinter use the Apache License 2.0,\n"
              "reproduced in the packaging section.\n")
    rule = "=" * 78
    body = "".join(f"\n{rule}\n{title}\n{rule}\n\n{text.strip()}\n" for title, text in sections)
    Path(output).write_text(header + body, encoding="utf-8")


if __name__ == "__main__":
    main(sys.argv[1])
