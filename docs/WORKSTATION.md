# CyberInvestors 4.3 workstation

## First five minutes

1. Keep your previous folder and backup. Extract the ZIP into a new writable folder on a Windows x64 PC. Run **Check-Windows.cmd** and review the result. To reuse a paper account, follow [the upgrade steps](WINDOWS-RELEASE.md) before opening a simulation view.
2. Run **Start-CyberInvestors.cmd**. The local server opens Edge in an app window when available, with the default browser as fallback. The console prints a private local address. Keep it open and keep the link private. Ctrl+C stops the server.
3. Check the source badge for **NSE Direct**. The standard Windows launcher uses [free delayed NSE quotes](NSE-DIRECT.md). Press Ctrl+K and type SBIN. Select the result, pin it and check its exchange timestamp. Open **Forecasts** to view experimental direction estimates, limitations and daily history. Click a row to inspect its timing. Public data is for information only.
4. Choose **Connections → Use demo feed** to try fictional prices, forecast details and the snapshot download. Choose **Connect folder** explicitly to use a previous export.
5. Open **Paper trading**. Select replay settings, start the virtual account, advance a step and pause. Open **Portfolio** to verify the ledger. The view selector gives access to all 15 simulation screens. Your market feed and paper trading remain separate.

## Market data and estimates

| Task | Where to go | What to expect |
| --- | --- | --- |
| View public quotes | NSE Direct | Delayed quotes, five fixed-rule estimates when eligible, daily chart and session statistics. No account or registration. |
| Stream NSE equities and indices | Connections → FYERS Standard | [Sign in daily](FYERS.md) with a non-trading app. Price history loads automatically. |
| Monitor an authorized feed | Connections → Open folder → Connect folder | Your exporter writes minute closes and daily history. No broker login is needed. |
| Download licensed snapshots | Connections → Connect SFTP | Provide your assigned NSE username. See [NSE setup](NSE.md) for prerequisites, server trust and historical data. |
| Use an optional broker | Connections → Start console login | Finish the hidden prompt in the launcher. Never paste credentials into search or a CSV. |
| Save a local scorecard | Connections → Save and score forecasts on this PC, then reconnect your real source | Records eligible estimates and outcomes locally. Only enable storage when permitted. The journal is unencrypted. |
| Inspect a daily report or archived study | Market data | The private reader accepts the formats described in the README. Imports here do not populate the forecast history folder. |
| Read headlines | News desk | Optional network access. Headlines are separate from the synthetic model inputs. |

**Local engine** indicates that the interface can reach the server on your PC. Check the selected source, time and freshness before reading a value. A displayed historical close may be the last observation for a closed session. The visible dashboard checks NSE Direct about once per minute during regular hours and the other forecast feeds every 15 seconds. Actual delivery depends on the source. CM01 supplies snapshots. A new tick may update the quote before a new completed minute is available.

NSE Direct uses actual daily OHLC values. With other feeds the chart groups close samples into intervals. Its wicks show the range of sampled closes, which can miss exchange highs and lows. Studies use the underlying close samples and reset across gaps. Switching the chart interval changes the display only. Estimates use completed observations at their own horizons. Missing history, gaps, staleness and session boundaries can suppress a result. See [forecast methodology and limitations](FORECASTS.md). No future accuracy is established.

## Local and shared simulation

The first local simulation view prepares the research dataset and opens the account under artifacts/desktop. The standalone private simulator retains its own account in the user profile. Back up both with **Backup-Paper.cmd** after closing them. Only simulated prices and virtual INR reach the paper engines. There is no broker order submission.

For shared research, start Docker Desktop and run **Start-Backend.cmd**. The first build needs network access. Sign into the shared view using the console token. If the backend is already running, choose **Connections → Switch to shared PostgreSQL**. The integrated client uses the local service on port 8000 and refreshes the shared view periodically. The standalone shared page remains available at [the local service](http://127.0.0.1:8000/). Use **Connections** to return to SQLite. Switching accounts does not merge balances or migrate jobs. See the README for service shutdown.

## Verification and troubleshooting

- **No window** — Open the full private launcher link on the same PC in an up-to-date browser. If the console has closed, restart the launcher.
- **No real prices** — For NSE Direct, run **Check-NSE.cmd**. For a folder feed, check the source status and [CSV format](NSE.md). A folder connection reads your exports. An empty folder supplies no prices. Use the demo to test the interface independently.
- **Account in use** — Stop other launchers using that account and reopen. Leave the lock file in place.
- **Desktop diagnostics** — The offline check uses disposable accounts, a temporary market profile and synthetic test data. It exercises the integrated HTTP session and verifies chart samples and five horizons. It cannot verify a provider subscription or forecast accuracy.
- **Source builds** — Run `python -m apps.terminal --nse-direct` from a configured checkout. The automated browser checks in checks/terminal.mjs exercise the actual interface against a temporary local server. The full release suite in checks/release.sh requires a disposable PostgreSQL setup, development dependencies and Chromium.
