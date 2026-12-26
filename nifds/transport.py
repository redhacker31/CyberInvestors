"""Cache the two representations of public synthetic fixtures, never account responses."""

import gzip
import json
import re


def accepts_gzip(value):
    quality = {}
    for member in value.lower().split(","):
        name, sep, param = member.partition(";")
        name = name.strip()
        if name not in {"gzip", "*"}:
            continue
        if not sep:
            quality[name] = True
        else:
            match = re.fullmatch(r"q\s*=\s*(0(?:\.\d{0,3})?|1(?:\.0{0,3})?)", param.strip())
            quality[name] = bool(match and float(match[1]) > 0)
    return quality.get("gzip", quality.get("*", False))


class StudyResponse:
    def __init__(self, data):
        self.raw = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
        self.compressed = gzip.compress(self.raw, compresslevel=6, mtime=0)

    def respond(self, accept_encoding):
        headers = {"Vary": "Accept-Encoding"}
        if accepts_gzip(accept_encoding or ""):
            headers["Content-Encoding"] = "gzip"
            return self.compressed, headers
        return self.raw, headers
