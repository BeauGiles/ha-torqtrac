#!/usr/bin/env python3
"""Unpack the recording from a Home Assistant diagnostics download.

    python3 tools/extract.py ~/Downloads/config_entry-torqeedo_torqtrac-....json

Writes a .jsonl file beside it, in the same format as tools/probe.py.
"""

import base64
import gzip
import json
import pathlib
import sys


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    path = pathlib.Path(sys.argv[1])
    recording = json.loads(path.read_text(encoding="utf-8"))["data"]["recording"]
    if not recording:
        sys.exit("This download has no recording. Turn on Record Bluetooth data first.")
    out = path.with_suffix(".jsonl")
    out.write_bytes(gzip.decompress(base64.b64decode(recording["jsonl_gzip_base64"])))
    print(f"{recording['rows']} rows written to {out}")


if __name__ == "__main__":
    main()
