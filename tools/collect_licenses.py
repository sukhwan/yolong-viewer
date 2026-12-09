"""Copy the license files of bundled Python packages into the build's licenses folder.

Usage: python tools/collect_licenses.py <dist licenses folder>
"""
import importlib.metadata as md
import os
import shutil
import sys

PACKAGES = {"pillow": "Pillow", "pi-heif": "pi-heif", "winrt-runtime": "PyWinRT"}

dest = sys.argv[1]
os.makedirs(dest, exist_ok=True)
for dist, label in PACKAGES.items():
    try:
        files = md.files(dist) or []
    except md.PackageNotFoundError:
        print(f"WARNING: {dist} not installed")
        continue
    for f in files:
        if "/licenses/" not in "/" + str(f).replace("\\", "/"):
            continue
        name, ext = os.path.splitext(os.path.basename(str(f)))
        target = os.path.join(dest, f"{label}-{name}{ext or '.txt'}")
        shutil.copyfile(f.locate(), target)
        print("license:", os.path.basename(target))
