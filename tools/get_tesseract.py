"""Put Tesseract OCR into the "tesseract" folder, for running from source and for build_exe.bat.

Usage: python tools/get_tesseract.py [folder]      (default: tesseract next to this repo's files)

Downloads the UB Mannheim Windows build (checked with SHA256), unpacks it with 7-Zip without
installing it, keeps only tesseract.exe and the DLLs it loads, removes their debug information
with strip (libtesseract alone shrinks from 97 MB to 3 MB; without strip a warning is printed,
on CI an error), and downloads the tessdata_fast data of the program's 10 languages.
A folder that is already complete is left alone. Needs 7-Zip (7z.exe).
"""
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "5.4.0.20240606"
SETUP_URL = ("https://github.com/UB-Mannheim/tesseract/releases/download/"
             f"v{VERSION}/tesseract-ocr-w64-setup-{VERSION}.exe")
SETUP_SHA256 = "c885fff6998e0608ba4bb8ab51436e1c6775c2bafc2559a19b423e18678b60c9"
TESSDATA_COMMIT = "87416418657359cb625c412a48b6e1d6d41c29bd"   # tessdata_fast, 2024-08-01
TESSDATA_URL = f"https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/{TESSDATA_COMMIT}/"
TESSDATA = {   # the program's languages (OCR_LANGS in yolong_viewer.py)
    "kor": "6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2",
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "deu": "19d219bbb6672c869d20a9636c6816a81eb9a71796cb93ebe0cb1530e2cdb22d",
    "fra": "ced037562e8c80c13122dece28dd477d399af80911a28791a66a63ac1e3445ca",
    "spa": "6f2e04d02774a18f01bed44b1111f2cd7f3ba7ac9dc4373cd3f898a40ea6b464",
    "rus": "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225",
    "mon": "a151a3806d61ac43619cd383896d551ba5c3b07388ffec6fc83c8c604d677570",
    "jpn": "1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d",
    "chi_sim": "a5fcb6f0db1e1d6d8522f39db4e848f05984669172e584e8d76b6b3141e1f730",
    "chi_tra": "529c5b5797d64b126065cd55f2bb4c7fd7b15790798091b1ff259941a829330b",
}
STAMP = "yolong-tesseract.txt"     # written last: the folder is complete


def fail(msg):
    sys.exit("get_tesseract: " + msg)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download(url, path, expected):
    print("download:", url)
    tmp = path + ".part"
    req = urllib.request.Request(url, headers={"User-Agent": "yolong-viewer-build"})
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        shutil.copyfileobj(r, f)
    got = sha256(tmp)
    if got != expected:
        os.remove(tmp)
        fail(f"wrong SHA256 for {url}\n  expected {expected}\n  got      {got}")
    os.replace(tmp, path)


def find_tool(name, dirs):
    found = shutil.which(name)
    if found:
        return found
    for d in dirs:
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None


def pe_imports(path):
    """Names of the DLLs a 64-bit PE file imports (lower case)."""
    data = open(path, "rb").read()
    pe = struct.unpack_from("<I", data, 0x3C)[0]
    nsec, opt_size = struct.unpack_from("<H", data, pe + 6)[0], struct.unpack_from("<H", data, pe + 20)[0]
    opt = pe + 24
    if struct.unpack_from("<H", data, opt)[0] != 0x20B:
        fail(f"{path} is not a 64-bit program")
    imp_rva = struct.unpack_from("<I", data, opt + 120)[0]   # data directory 1: imports
    secs = [struct.unpack_from("<IIII", data, opt + opt_size + 40 * i + 8) for i in range(nsec)]

    def off(rva):
        for vsize, vaddr, rsize, raddr in secs:
            if vaddr <= rva < vaddr + max(vsize, rsize):
                return rva - vaddr + raddr
        fail(f"bad import table in {path}")

    names, p = [], off(imp_rva)
    while True:
        name_rva = struct.unpack_from("<I", data, p + 12)[0]
        if name_rva == 0:
            return names
        n = off(name_rva)
        names.append(data[n:data.index(b"\0", n)].decode("ascii").lower())
        p += 20


def complete(dest):
    stamp = os.path.join(dest, STAMP)
    if not os.path.isfile(stamp):
        return False
    lines = open(stamp, encoding="utf-8").read().split()
    return (lines[:1] == [VERSION] and lines[1:2] == [TESSDATA_COMMIT]
            and all(os.path.isfile(os.path.join(dest, "tessdata", f"{l}.traineddata")) for l in TESSDATA)
            and os.path.isfile(os.path.join(dest, "tesseract.exe")))


def main():
    dest = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "tesseract"))
    if complete(dest):
        print("get_tesseract: already there:", dest)
        return
    seven = find_tool("7z.exe", [os.path.join(os.environ.get(v, ""), "7-Zip")
                                 for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)")])
    if not seven:
        fail("7-Zip (7z.exe) not found. Install it: winget install 7zip.7zip")
    strip = find_tool("strip.exe", [r"C:\mingw64\bin", r"C:\msys64\mingw64\bin", r"C:\msys64\ucrt64\bin",
                                    r"C:\Strawberry\c\bin", r"C:\Tools\Strawberry\c\bin"])

    with tempfile.TemporaryDirectory() as work:
        setup = os.path.join(work, "setup.exe")
        download(SETUP_URL, setup, SETUP_SHA256)
        unpacked = os.path.join(work, "x")
        subprocess.run([seven, "x", "-y", f"-o{unpacked}", setup], check=True, stdout=subprocess.DEVNULL)

        # tesseract.exe and every DLL of the build that it loads, directly or through another DLL
        have = {f.lower(): f for f in os.listdir(unpacked)}
        files, todo = [], ["tesseract.exe"]
        while todo:
            name = todo.pop()
            if name in files:
                continue
            files.append(name)
            todo += [d for d in pe_imports(os.path.join(unpacked, have[name])) if d in have]

        new = dest + ".new"
        shutil.rmtree(new, ignore_errors=True)
        os.makedirs(os.path.join(new, "tessdata"))
        for name in sorted(files):
            shutil.copy2(os.path.join(unpacked, have[name]), os.path.join(new, have[name]))
        shutil.copy2(os.path.join(unpacked, "doc", "LICENSE"), os.path.join(new, "LICENSE.txt"))

    if strip:
        for name in files:
            subprocess.run([strip, "--strip-unneeded", os.path.join(new, have[name])], check=True)
    elif os.environ.get("CI"):
        fail("strip.exe not found (MinGW binutils); without it the installer grows by about 95 MB")
    else:
        print("WARNING: strip.exe not found; the DLLs keep their debug information (about +95 MB)")

    for lang, digest in TESSDATA.items():
        download(TESSDATA_URL + f"{lang}.traineddata", os.path.join(new, "tessdata", f"{lang}.traineddata"), digest)

    out = subprocess.run([os.path.join(new, "tesseract.exe"), "--tessdata-dir", os.path.join(new, "tessdata"),
                          "--list-langs"], capture_output=True, text=True)
    langs = set(out.stdout.split())
    if out.returncode != 0 or not set(TESSDATA) <= langs:
        fail(f"tesseract.exe does not run:\n{out.stdout}{out.stderr}")
    with open(os.path.join(new, STAMP), "w", encoding="utf-8") as f:
        f.write(f"{VERSION}\n{TESSDATA_COMMIT}\n")

    shutil.rmtree(dest, ignore_errors=True)
    os.replace(new, dest)
    size = sum(os.path.getsize(os.path.join(d, f)) for d, _, fs in os.walk(dest) for f in fs)
    print(f"get_tesseract: {len(files)} program files + {len(TESSDATA)} languages, "
          f"{size / 1048576:.0f} MB -> {dest}")


if __name__ == "__main__":
    main()
