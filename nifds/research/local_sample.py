"""Analyze an authorized synthetic CSV separately from the bundled terminal and shared account."""

import argparse
import json
import os
import tempfile
import webbrowser
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

from nifds.research.baseline import evaluate
from nifds.research.demo import ROOT, render
from nifds.research.replay import examples, parse


def analyze(path, destination):
    with path.open("rb") as f:
        raw = f.read(16 * 1024**2 + 1)
    if len(raw) > 16 * 1024**2:
        raise ValueError("CSV exceeds 16 MiB")
    digest = sha256(raw).hexdigest()
    folder = destination / digest
    folder.mkdir(parents=True, exist_ok=True)
    archive = folder / "bars.csv"
    try:
        data = raw.decode("utf-8-sig")
        bars = parse(data)
        if not bars or any(not (226 <= b.end.hour * 60 + b.end.minute <= 300) for b in bars):
            raise ValueError("Expected SIM minute closes between 03:46 and 05:00 UTC")
        for b in bars:
            if any(
                v.as_tuple().exponent < -8 or v > 10**10 or v < Decimal("1e-8")
                for v in (b.high, b.low, b.opening, b.close)
            ):
                raise ValueError("Check price range and decimal precision")
        counts = {}
        matrix = examples(bars, exclusions=counts)
        runs = {h: evaluate(rows) for h, rows in matrix.items()}
    except (ValueError, ArithmeticError) as exc:
        (folder / "quarantine.json").write_text(
            json.dumps({"input_sha256": digest, "reason": str(exc)}), encoding="utf8"
        )
        raise ValueError(f"Sample excluded. {exc}") from exc
    if archive.exists():
        if archive.stat().st_size != len(raw) or archive.read_bytes() != raw:
            raise ValueError("Archived sample failed its checksum. Keep it for investigation.")
    else:
        with tempfile.NamedTemporaryFile(dir=folder, delete=False) as tmp:
            tmp.write(raw)
        try:
            os.replace(tmp.name, archive)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    report = dict(
        synthetic=True,
        input_sha256=digest,
        bars=len(bars),
        seed=None,
        excluded_labels=counts,
        symbols=sorted({b.symbol for b in bars}),
        sessions=sorted({b.end.date().isoformat() for b in bars}),
        policy=dict(
            anchor="CANDLE_CLOSE",
            cutoff_seconds=3,
            revision="latest known at cutoff",
            session="03:45–05:00 UTC",
        ),
        runs=runs,
    )
    (folder / "run.json").write_text(json.dumps(report, indent=2, allow_nan=False), encoding="utf8")
    html = render(report).replace(
        "Five simulated stocks across eight short sessions. The first six sessions train the models. The final two test them on later observations.",
        f"Imported synthetic sample · {len(bars):,} unique revisions across {len(report['sessions'])} sessions. Each horizon reserves its last two eligible sessions for validation.",
    )
    out = folder / "index.html"
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument(
        "--synthetic",
        action="store_true",
        required=True,
        help="Confirm this is a permitted synthetic sample",
    )
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    output = analyze(args.csv, ROOT / "artifacts" / "imports")
    print(output)
    if args.open:
        webbrowser.open(output.as_uri())
