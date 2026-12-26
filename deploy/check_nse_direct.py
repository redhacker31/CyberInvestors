"""Optional foreground check. No account, secrets or saved price files."""

from contextlib import closing

from nifds.connectors.nse_public import INDEX, PublicNSE


def main():
    failed = False
    print("Contacting NSE directly. Quotes normally lag 1-3 minutes.")
    print(
        "Educational estimates only. Minute checks need a regular trading session and a warm-up. Times are IST."
    )
    print("Monthly directions trailed always predicting a rise on 20 archived stocks.")
    with closing(PublicNSE()) as src:
        for key in [*INDEX, "NSE|RELIANCE"]:
            result = src.describe(key)
            q = result["quote"]
            when = q["asof"][:19].replace("T", " ") + " IST / " + q["status"] if q else "No quote"
            rows = len(result["daily"])
            print(f"{key.split('|')[1]}   {when}   {rows} completed daily bars", flush=True)
            if len(result["outlook"]) != 5:
                failed = True
            for row in result["outlook"]:
                status = row.get("signal") or row["reason"].replace("·", "-")
                unit = "months" if row["unit"] == "month" and row["h"] > 1 else row["unit"]
                print(f"  {row['h']} {unit} / {status}")
                if row["unit"] == "month" and "signal" not in row:
                    failed = True
            for note in result["notes"]:
                print("  " + note)
            failed |= not q or not rows
    if failed:
        print("Some checks failed. See docs/NSE-DIRECT.md and try again later.")
        return 1
    print(
        "Both NSE services and monthly calculations responded. This does not verify latency or accuracy."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
