"""Fetch the native DLLs WeasyPrint needs (Pango/Cairo/GLib stack) into a
project-local .gtk/ directory — Windows dev machines only, no admin rights
or system install required. Linux (Docker/CI) gets these from apt instead.

Usage:  python scripts/fetch_gtk_dlls.py

Downloads prebuilt packages from the MSYS2 mingw64 repo and extracts just
the DLLs. settings.py points WEASYPRINT_DLL_DIRECTORIES at .gtk/ when it
exists.
"""

import io
import re
import sys
import tarfile
import urllib.request
from pathlib import Path

try:
    import zstandard
except ImportError:
    sys.exit("Run:  pip install zstandard   (dev-only helper dependency)")

REPO = "https://repo.msys2.org/mingw/mingw64/"
DEST = Path(__file__).resolve().parent.parent / ".gtk"

# Pango + the transitive closure of DLLs it pulls in.
PACKAGES = [
    "pango",
    "cairo",
    "glib2",
    "harfbuzz",
    "fontconfig",
    "freetype",
    "fribidi",
    "gdk-pixbuf2",
    "libffi",
    "pcre2",
    "zlib",
    "libpng",
    "expat",
    "bzip2",
    "brotli",
    "graphite2",
    "libiconv",
    "gettext-runtime",
    "libthai",
    "libdatrie",
    "gcc-libs",
    "pixman",
    "libwinpthread-git",
    "libsystre",
    "libtre-git",
]


def latest_filename(index: str, package: str) -> str | None:
    pattern = rf'href="(mingw-w64-x86_64-{re.escape(package)}-[0-9][^"]*?\.pkg\.tar\.zst)"'
    matches = re.findall(pattern, index)
    return sorted(matches)[-1] if matches else None


def main():
    DEST.mkdir(exist_ok=True)
    (DEST / "bin").mkdir(exist_ok=True)
    print(f"Fetching package index from {REPO} ...")
    index = urllib.request.urlopen(REPO, timeout=60).read().decode("utf-8", "replace")

    dctx = zstandard.ZstdDecompressor()
    extracted = 0
    for package in PACKAGES:
        filename = latest_filename(index, package)
        if not filename:
            print(f"  !! no package found for {package} (skipping)")
            continue
        print(f"  {filename}")
        blob = urllib.request.urlopen(REPO + filename, timeout=300).read()
        with dctx.stream_reader(io.BytesIO(blob)) as reader:
            with tarfile.open(fileobj=io.BytesIO(reader.read())) as tar:
                for member in tar.getmembers():
                    name = member.name
                    if name.startswith("mingw64/bin/") and name.endswith(".dll"):
                        target = DEST / "bin" / Path(name).name
                        source = tar.extractfile(member)
                        target.write_bytes(source.read())
                        extracted += 1

    write_fonts_conf()
    print(f"\nExtracted {extracted} DLLs into {DEST}")
    print("Verify with:  python -c \"import weasyprint; print(weasyprint.__version__)\"")


def write_fonts_conf():
    """Minimal fontconfig config so Pango finds Windows fonts without a
    system fontconfig install. mingw fontconfig resolves its config as
    <dll dir>/../etc/fonts/fonts.conf, hence the bin/ + etc/fonts layout."""
    conf_dir = DEST / "etc" / "fonts"
    conf_dir.mkdir(parents=True, exist_ok=True)
    cache = DEST / "fontcache"
    cache.mkdir(exist_ok=True)
    (conf_dir / "fonts.conf").write_text(
        f"""<?xml version="1.0"?>
<fontconfig>
  <dir>C:\\Windows\\Fonts</dir>
  <cachedir>{cache}</cachedir>
</fontconfig>
""",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
