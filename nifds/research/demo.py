"""Rebuild the self-contained synthetic research report with no network calls."""

import argparse
import json
import webbrowser
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

from nifds.research.baseline import evaluate
from nifds.research.replay import examples, parse, synthetic_csv
from nifds.version import VERSION

ROOT = Path(__file__).resolve().parents[2]
IST = timezone(timedelta(hours=5, minutes=30))


def panel(horizon, run):
    rows = ""
    for key, label in [
        ("logistic", "Logistic regression"),
        ("frequencies", "Training frequencies"),
    ]:
        m = run[key]
        rows += f"<tr><th>{label}</th><td>{m['log_loss']:.4f}</td><td>{m['brier']:.4f}</td><td>{m['accuracy']:.1%}</td></tr>"
    delta = run["frequencies"]["log_loss"] - run["logistic"]["log_loss"]
    observations = ""
    for r in run["examples"]:
        at = datetime.fromisoformat(r["at"]).astimezone(IST).strftime("%d %b · %H:%M")
        values = "".join(f"<td>{value:.1%}</td>" for value in r["p"])
        observations += f"<tr><th>{r['symbol']}</th>{values}<td>{r['outcome']}</td></tr>"
    return f"""<section id="h{horizon}"><div class="line"><h2>{horizon}-minute horizon</h2>
    <span>{run["train_count"]:,} training rows &nbsp; / &nbsp; {run["validation_count"]:,} validation rows</span></div>
    <div class="card"><h3>Validation results</h3>
    <p>The model had {"lower" if delta > 0 else "higher" if delta < 0 else "equal"} log loss compared with the class-frequency baseline. Absolute difference &nbsp; {abs(delta):.4f}.</p>
    <div class="scroll"><table><thead><tr><th>Model</th><th>Log loss</th><th>Brier score</th><th>Accuracy</th></tr></thead><tbody>{rows}</tbody></table></div>
    <p>Lower log loss and Brier scores indicate better probability estimates on this sample.</p></div>
    <div class="card"><h3>Last validation snapshot &nbsp; · &nbsp; {at} IST</h3>
    <div class="scroll"><table><thead><tr><th>Instrument</th><th>Up</th><th>Flat</th><th>Down</th><th>Observed</th></tr></thead><tbody>{observations}</tbody></table></div>
    <p>Probabilities are rounded. Outcomes are shown only after each target has matured.</p></div></section>"""


def render(report):
    return (
        """<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>CYBERINVESTORS · Offline research</title>
    <style>
    *{box-sizing:border-box}body{background:#081522;color:#e9f2fa;font:16px/1.55 system-ui;margin:0}
    main{max-width:1000px;margin:auto;padding:32px 5vw 60px}header,.line,nav{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
    header{font-weight:750;letter-spacing:.1em;color:#6fecd0;font-size:14px;border-bottom:1px solid #325268;padding-bottom:20px}
    header span{background:#49381c;color:#ffda8b;padding:5px 12px;border-radius:5px;font-size:12px}
    h1{font-size:clamp(30px,5vw,50px);line-height:1.1;letter-spacing:-.04em;margin:40px 0 15px}
    h2,h3{margin:0}h3{font-size:17px}p,.line span{color:#b5cadb}p{margin:10px 0}
    nav{justify-content:flex-start;margin-top:24px}a{color:#78ebd0}nav a{border:1px solid #376371;border-radius:6px;padding:7px 16px;text-decoration:none}
    a:hover,a:focus-visible{background:#214451;color:white}section{margin:34px 0;scroll-margin:20px}section:target h2{color:#72e9ca}
    .card{border-radius:12px;background:#112638;border:1px solid #27465b;padding:20px;margin-top:14px}
    .card p{font-size:14px}.scroll{overflow:auto}table{width:100%;border-collapse:collapse;margin:15px 0;font-variant-numeric:tabular-nums}
    th,td{text-align:right;padding:11px 8px;border-bottom:1px solid #29475b;white-space:nowrap;font-size:15px}
    th:first-child{text-align:left}thead th{color:#93b3cc;font-size:13px}tbody th{color:#8fe8d8}
    footer{border-top:1px solid #325268;padding-top:18px;color:#b5cadb}summary{cursor:pointer}
    </style><main><header>CYBERINVESTORS &nbsp; / &nbsp; V__VERSION__ <span>OFFLINE · SYNTHETIC DATA</span></header>
    <h1>Market replay</h1>
    <p>Five simulated stocks across eight short sessions. The first six sessions train the models. The final two test them on later observations.</p>
    <p>This exercise checks the software. It provides no evidence about real NSE returns.</p>
    <nav><a href="#h5">5 minutes</a><a href="#h15">15 minutes</a><a href="#method">Method</a></nav>"""
        + "".join(panel(horizon, run) for horizon, run in report["runs"].items())
        + """
    <footer id="method"><h3>How this run works</h3>
    <p>Each model uses a five-minute price return, fifteen-minute realized volatility and the gap from a volume-weighted average price proxy. The input cutoff occurs three seconds after each minute close. The baseline uses class frequencies from training only.</p>
    <p>These estimates are uncalibrated. Overlapping samples are dependent. No trades, brokerage costs, news or live data enter this demonstration.</p>
    <a href="run.json">Run details and model weights</a> · <a href="bars.csv">Synthetic candles</a>
    </footer></main></html>"""
    ).replace("__VERSION__", VERSION)


def build(directory):
    data = synthetic_csv()
    bars = parse(data)
    report = {
        "synthetic": True,
        "seed": 42,
        "bars": len(bars),
        "input_sha256": sha256(data.encode()).hexdigest(),
        "policy": {
            "anchor": "CANDLE_CLOSE",
            "cutoff_seconds": 3,
            "classes": ["UP", "FLAT", "DOWN"],
            "neutral_band": "max(0.0002, 0.25 * rv_15 * sqrt(horizon / 15))",
            "label_vintage": "target close plus 3 seconds",
            "session": "03:45–05:00 UTC",
        },
        "runs": {h: evaluate(rows) for h, rows in examples(bars).items()},
    }
    directory.mkdir(parents=True, exist_ok=True)
    for name, content in [
        ("bars.csv", data),
        ("run.json", json.dumps(report, indent=2, allow_nan=False)),
        ("index.html", render(report)),
    ]:
        (directory / name).write_text(content, encoding="utf-8", newline="\n")
    return directory / "index.html"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--open", action="store_true")
    args = parser.parse_args()
    path = build(ROOT / "artifacts" / "offline")
    print(f"Synthetic replay completed. Open {path}")
    if args.open:
        webbrowser.open(path.as_uri())
