#!/usr/bin/env python3
"""Stage existing browser assets as OpenWrt SDK package source, without a router."""

import argparse
from html.parser import HTMLParser
from pathlib import Path
import shutil
import sys
import tempfile
from urllib.parse import unquote, urlsplit


HERE = Path(__file__).resolve().parent
ROUTERS = HERE.parent
DEFAULT_DIST = ROUTERS / "console" / "dist"
DEFAULT_OUTPUT = ROUTERS / "release" / "openwrt-package" / "teavpn-console"
STATIC_SUFFIXES = {".html", ".js", ".css", ".svg", ".png", ".ico", ".webp", ".woff", ".woff2", ".json", ".txt"}


class EntryParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.references = []
        self.has_base = False

    def handle_starttag(self, tag, attrs):
        if tag == "base":
            self.has_base = True
        for name, value in attrs:
            if name in ("src", "href") and value:
                self.references.append(value)


def validate_assets(source):
    source = Path(source)
    if source.is_symlink() or not source.is_dir():
        raise ValueError("Build directory is missing or is a symlink. Run the router console build first.")
    paths = sorted(source.rglob("*"))
    files = []
    for path in paths:
        relative = path.relative_to(source)
        if path.is_symlink():
            raise ValueError("Static assets must not contain symlinks: " + str(relative))
        if any(part.startswith(".") for part in relative.parts):
            raise ValueError("Hidden files are not part of the static package: " + str(relative))
        if path.is_dir():
            continue
        if not path.is_file() or path.suffix.lower() not in STATIC_SUFFIXES:
            raise ValueError("Unsupported static file: " + str(relative))
        if len(relative.parts) == 1:
            if relative.name not in {"index.html", "icon.svg", "icon.png", "favicon.ico"}:
                raise ValueError("Unexpected top-level build file: " + str(relative))
        elif relative.parts[0] != "assets":
            raise ValueError("Assets must be inside assets/: " + str(relative))
        files.append(relative)
    if Path("index.html") not in files:
        raise ValueError("index.html is missing. Run the router console build first.")
    parser = EntryParser()
    parser.feed((source / "index.html").read_text(encoding="utf-8"))
    if parser.has_base:
        raise ValueError("index.html must not override its base URL; the UI is served below /teavpn/.")
    for reference in parser.references:
        url = urlsplit(reference)
        path = Path(unquote(url.path))
        if url.scheme or url.netloc or url.path.startswith("/") or ".." in path.parts or "\\" in reference:
            raise ValueError("Use local relative asset paths for /teavpn/: " + reference)
        if not url.path or path not in files:
            raise ValueError("Referenced local asset is missing: " + reference)
    return files


def stage_package(source=DEFAULT_DIST, output=DEFAULT_OUTPUT):
    source = Path(source).absolute()
    output = Path(output).absolute()
    if output.name != "teavpn-console":
        raise ValueError("The output directory must be named teavpn-console.")
    if output.is_symlink() or any(parent.is_symlink() for parent in output.parents):
        raise ValueError("The output path must not contain symlinks.")
    source_resolved, output_resolved = source.resolve(), output.resolve()
    if source_resolved == output_resolved or source_resolved in output_resolved.parents or output_resolved in source_resolved.parents:
        raise ValueError("Build input and package output must be separate directories.")
    files = validate_assets(source)
    if output.exists():
        if not output.is_dir() or any(path.name not in {"Makefile", "files"} for path in output.iterdir()):
            raise ValueError("Refusing to replace a directory that is not a staged TEA VPN package.")
        if not (output / "Makefile").is_file() or (output / "Makefile").read_bytes() != (HERE / "Makefile").read_bytes():
            raise ValueError("Existing package recipe differs; move it aside before staging again.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".tea-openwrt-stage-", dir=output.parent) as temporary:
        staged = Path(temporary) / "teavpn-console"
        staged.mkdir(mode=0o755)
        shutil.copyfile(HERE / "Makefile", staged / "Makefile")
        (staged / "Makefile").chmod(0o644)
        total_bytes = 0
        for relative in files:
            destination = staged / "files" / relative
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
            shutil.copyfile(source / relative, destination)
            destination.chmod(0o644)
            total_bytes += destination.stat().st_size
        # Existing output is generated-only and already checked above. Validate and
        # copy the complete replacement before touching the previous stage.
        if output.exists():
            shutil.rmtree(output)
        staged.rename(output)
    return {"path": str(output), "files": len(files), "bytes": total_bytes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST, help="Already-built router console directory")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Generated teavpn-console SDK package directory")
    args = parser.parse_args()
    try:
        result = stage_package(args.dist, args.output)
    except (ValueError, OSError) as error:
        print("OpenWrt package staging failed: " + str(error), file=sys.stderr)
        return 1
    print("OpenWrt SDK package source: " + result["path"])
    print("Static payload: {files} files, {bytes} bytes. No SDK binary package was built.".format(**result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
