# CYBERINVESTORS 4.3

Extract the entire Windows x64 ZIP into a fresh, writable directory. Keep your previous installation and backup. Run **Check-Windows.cmd**, then **Start-CyberInvestors.cmd**. Keep the launcher open. The ZIP includes Python. The standard desktop needs neither a provider login nor Docker. Stop it with Ctrl+C.

**[NSE Direct](docs/NSE-DIRECT.md)** opens automatically. This free public NSE connection needs an internet connection and no registration. Press Ctrl+K to search by equity symbol. Nifty 50 and Bank Nifty stay pinned. Quotes usually lag by 1–3 minutes and the chart shows completed daily candles. Check the exchange time beside the price. Run **Check-NSE.cmd** to test connectivity. Use **Start-Demo.cmd** for an offline session.

**Open Direction estimates** on the overview or choose Forecasts. NSE Direct shows experimental 5-minute, 15-minute and 1/2/3-month directions from a fixed momentum rule. Minute estimates need fresh delayed quotes spanning 3 or 6 minutes of regular trading. Their targets run from exchange time, so part of each interval has already passed. Monthly estimates use the latest completed daily close. Unsupported instruments and missing data can leave rows unavailable.

This educational rule trailed an always-rise guess in all three monthly tests on 20 archived equities. Its intraday accuracy is unknown. Use it only for personal learning. Public prices stay separate from model training, journal recording and paper trading. For streaming with a personal FYERS account, [follow the optional sign-in guide](docs/FYERS.md).

The [unified workstation](docs/WORKSTATION.md) brings charts, search, watchlists, estimates, imports, news, paper trading, portfolio analytics and research into one window. Use **Connections** to attach an authorized NSE export or licensed CM01 snapshots without Upstox. See [NSE setup](docs/NSE.md). No subscription, credentials or live prices are included.

The separate historical comparison model for NIFTY 50, BANK NIFTY and supported NSE equities has five research horizons of 5 and 15 minutes and 1, 2 and 3 calendar months on supported forecast feeds with sufficient history. See [the forecast guide](docs/FORECASTS.md) for model limits and the archived baseline comparison. Use **Start-Forecast-Demo.cmd** for a disconnected preview. The previous Upstox service remains optional.

The forecast dashboard is an experimental research tool. On the 20-stock archive, the monthly model beat the frequency baseline at one month, trailed at two and tied at three. No accuracy on future prices is established. The software cannot place real orders.

## Earlier changes in 3.3

Read [the audit fixes and limitations](docs/RELEASE-3.3.md) before upgrading. A stopped paper account can close all positions at the next replay price after confirmation. Use **Start-NSE-Journal.cmd** to record and score eligible estimates locally. Use **Start-Live-Forecasts.cmd** to leave recording off.

## Existing tools

The paper terminal runs on synthetic prices, events and virtual INR. Its 15 views use the same forecast and paper accounting code on the laptop and on the optional shared backend. Accounts remain separate. The private market reader can display permitted historical files or read-only snapshots. It cannot route orders or feed those prices into the paper account.

### New in 2.2.1

Open **Portfolio analytics** to replay the complete paper journal, inspect minute-by-minute equity and download completed trades as CSV. **Backtesting** shows the same breakdown for each full simulation. The Windows check now produces a local diagnostic report and runs an isolated workload. Read the [upgrade and backup notes](docs/WINDOWS-RELEASE.md) before moving a 2.2 account.

## Choose a launcher

Use a writable local folder. The Windows x64 build bundles Python for desktop use. Source checkouts support Python 3.12 or 3.13. The Windows runtime and backend container use Python 3.13. Keep all services on loopback.

| Goal | Windows | Other platforms |
| --- | --- | --- |
| Test public FYERS access | Check-FYERS.cmd | python -m deploy.check_fyers |
| Check a Windows x64 build | Check-Windows.cmd | Run only on an extracted Windows distribution |
| Back up both paper accounts | Close the simulators and run Backup-Paper.cmd | See the platform notes |
| Recover a separate review copy | Drag a .cipaper file onto Review-Backup.cmd | Windows profile required |
| Install for this Windows user | Install-Windows.cmd | Optional, Windows only |
| Inspect a local daily report | Start-Private.cmd | `python3.12 -m apps.private` |
| Connect permitted quote snapshots | Start-Upstox.cmd | `python3.12 -m apps.private --upstox` |
| Open the NSE data folder | Open-NSE-Folder.cmd | See docs/NSE.md |
| Watch your NSE export | Start-Live-Forecasts.cmd | python -m apps.outlook --nse |
| Fetch licensed NSE one-minute snapshots | Start-NSE-SFTP.cmd | python -m apps.outlook --nse-sftp |
| Connect optional Upstox quotes | Start-Upstox-Forecasts.cmd | python -m apps.outlook --live |
| Test the optional Upstox directory | Check-Connection.cmd | python -m apps.outlook --check-network |
| Open the offline preview | Start-Forecast-Demo.cmd | python -m apps.outlook |
| Open NSE Direct and the unified terminal | Start-CyberInvestors.cmd | `python -m apps.terminal --nse-direct` |
| Check NSE quotes and history | Check-NSE.cmd | `python -m deploy.check_nse_direct` |
| Open the offline terminal | Start-Demo.cmd | `python -m apps.terminal --demo` |
| Use saved research jobs and shared controls | Start Docker Desktop, then Start-Backend.cmd | Follow the Compose steps below |
| Read the included report immediately | Open sample-report/index.html | Same file |
| Rebuild the two-model report | Start-Offline.cmd | `python3.12 -m nifds.research.demo --open` |
| Analyze a permitted synthetic sample | Drop a CSV on Import-Sample.cmd | `python3.12 -m nifds.research.local_sample sample-report/bars.csv --synthetic --open` |

The paper terminal uses only the Python standard library and a browser. The Windows ZIP includes the live dashboard dependencies. Source users should run uv sync --locked with development dependencies and use uv run python -m apps.outlook --nse for folder mode. It opens a random local port. If no window appears, copy the printed URL into your browser. Anyone who can access that local session is treated as the owner. Run one server per folder. The integrated workstation opens the local account on first use of a simulation view. Close other copies before using that account. A separate SQLite lock prevents an accidental second startup from pausing an active account. The lock releases on exit, including after a crash. Leave the lock file in place. Stop with Ctrl+C, then back up artifacts/desktop/account.sqlite3. Never distribute the artifacts directory.

See [Windows release notes](docs/WINDOWS-RELEASE.md) for backup locations, recovery and verification limits.

## First session

1. Open Command centre. Choose SIM.A and inspect its chart. In AI intelligence compare the expected return with the round-trip cost and inspect the ridge contributions. The direction model and mean-return model are separate.
2. Open Event intelligence. A synthetic 5,000 crore contract over five years gives a 4% annual scale against the assumed 25,000 crore annual sales. The correction changes the amount only after its timestamp. News is a modeled input. It supplies no evidence of market profitability.
3. In Paper trading choose Market + news, 15 minutes and 1 bp. Apply to account before the first fill. Start and step one minute. Portfolio analytics shows the first synthetic fill. At the default 9 bp the same replay has no entries. Changing the study selectors alone only changes research views.
4. In System monitoring disconnect news for the market fallback or simulate stale prices. Stale prices pause the clock and hide marks. Restore prices and start again. Kill preserves holdings. Review before resuming. The shared edition restricts resume and reset to owners. An account with holdings must finish its scheduled exits before reset in either edition.
5. In shared mode, use the watchlist buttons, then open Strategy laboratory. Select ABLATION and All four, queue a study and inspect or download it when complete. Reloading the page clears the browser token. Reconnect to the same owner profile to recover the ten most recent jobs.

## Shared terminal with Docker Compose

The launcher requires Docker with Compose v2, Buildx and either the bundled runtime or Python 3.12–3.13. The first build downloads containers and dependencies. In the extracted folder run the following commands. Windows users can substitute `py -3.12` for Python.

```sh
python3.12 -m deploy.bootstrap --pin
docker compose up -d --build
docker compose ps -a
docker compose run --rm --no-deps token
```

Wait for setup to exit successfully and the API to become healthy. Open [the terminal](http://127.0.0.1:8000/) and paste the printed token. Check [readiness](http://127.0.0.1:8000/readyz) or [interactive API documentation](http://127.0.0.1:8000/docs). The application assets are local. The optional documentation page may need internet. If a study stays queued, check `docker compose logs worker setup api` and the worker status in System monitoring. Stop with `docker compose down`. Keep the volume and .env together. Never commit .env.

Bootstrap creates three independent passwords. When upgrading a previous installation it preserves the existing passwords and appends the missing worker password. Back up the old database and .env before upgrading. Reuse the existing project volume. Run setup before serving the new code. Migrations 001–006 retain their checksums. Migration 007 adds integrity checks, revision notifications and a chained audit log. Let earlier jobs finish before upgrading. Resubmit old queued jobs using the updated protocol. Register a fresh study using the current protocol. Seed is repeatable and preserves revoked grants. A failed migration requires investigation before starting the server.

The launcher rotates the previous launcher token for a stable local owner. Tokens expire after 24 hours. For another principal use the command `docker compose run --rm --no-deps token python -m nifds.manage token --role viewer` with viewer, researcher, operator or owner. Viewers can inspect shared state. Researchers create, cancel and export their own jobs. Operators change their watchlist and control ordinary replay actions. Only owners review models, access the administrative audit, restore killed sessions or archive the active replay. To revoke a token use `docker compose run --rm --no-deps token python -m nifds.manage revoke` and enter it at the hidden prompt.

## Experiments and data

| Profile | Inputs and split | Outputs |
| --- | --- | --- |
| Desktop and shared paper replay | 3,000 one-minute bars, five synthetic names, eight sessions. Fit 1–7 December on five sessions, calibrate 8 December, validate 9–10 December 2026. | Market and event models at 5 and 15 minutes. Sixteen replays at 1, 3, 9 and 18 bp. |
| Shared jobs | Separate 4,200-bar fixture with 105 minutes per session. Train on 1–4 December, validate on 7 December, calibrate on 8 December, measure later diagnostics on 9 December. | 5, 15, 30 or 60 minutes. The worker excludes 10 December from fitting and scoring. Training and diagnostic studies cannot approve a model. |
| Static report | Original 75-minute fixture, first six sessions fit, last two validate. | Uncalibrated market-only classification against training frequencies. |
| CSV sample | Only locally authorized synthetic names SIM.A to SIM.E with the supplied format. At least four eligible sessions per horizon and all three training classes. | Isolated static baseline under artifacts/imports with input digest. Invalid files stay in local quarantine. |

CSV columns in order are `symbol,end,available_at,revision,open,high,low,close,volume`. An optional trailing adjustment_version column identifies changes of basis. Use timezone-aware minute closes from 03:46 through 05:00 UTC and nonnegative integer volume. Do not import provider data or personal information. This local analysis does not replace the shared dataset or invent disclosures for your sample.

Inputs use only revisions available by close plus three seconds. The label uses the target close vintage plus three seconds. Gaps, unobserved targets, unresolved changes of basis and session crossings suppress examples. Features include five-minute return, 15-minute realized volatility, cumulative VWAP gap and, for event models, contract scale, guidance and presence. Temperature scaling and empirical residual quantiles use a separate session. Overlapping observations are dependent. The diagnostics include log loss, Brier score, accuracy, reliability bins, pinball loss and interval coverage. The final test is reserved by the worker, with no claim of an independent blind assessment.

The synthetic clock issues at close plus five seconds. Immediate orders arrive after a modeled 250 ms delay and fill at the next close. Exits use the original target. The assumed round-trip cost is split over the two fills with half-up rounding in integer paise. For reporting only, fees, spread and slippage use a 4 to 3 to 2 allocation. Risk uses 5% per name, 10% per sector, 20% gross, five names, a volatility cap and 1% of minute volume. Loss limits are 1% per session, 2% across this same-week replay and 3% from the peak. Shock tests cover a 3% market drop, a 5% sector drop and doubled exit costs. The separate quote example in Backtesting tests a 250 ms delay, depth depletion, partial fills and per-fill fees. It uses a synthetic book and has no effect on the account. The risk report concerns virtual replay only. System status always disables live entry.

## API and operations

See [the API guide](docs/OPERATIONS.md), [the 24-operation contract](docs/contracts/openapi.yaml), [the stream schema](docs/contracts/stream.schema.json) and [release evidence](MILESTONES.md). The original traceability CSV is a planning baseline. The new [verification ledger](docs/verification.csv) records what was checked and what still needs evidence.

## Private desk

The reader starts with network feeds off. Choose **Import NSE report** for one permitted daily equity CSV, or a ZIP containing one CSV. The reader accepts the modern TradDt or legacy DATE1 layout. It displays EQ rows by volume. The underlying report stays on the PC. Loading the [retired archive trial](docs/TRIAL.md) downloads a pinned archive if the cache is empty. You may supply the exact ZIP in Sources. Reject a checksum mismatch and verify the source before trying again. **Enable ET headlines** turns on the five-minute RSS reader. Headlines never train the paper models.

Open the separate Upstox launcher only with permission for the intended uses. Confirm locally and provide 1–20 NSE equity instrument keys and a read-only [Analytics Token](https://upstox.com/developer/api-documentation/analytics-token/) at the hidden console prompt. Do not send it in chat, type it in a command or store it in a file. No order or account endpoint is used. Snapshot polling is not a tick feed. Quotes and last trades expire after ten seconds. A missing heartbeat beyond fifteen seconds or a closed session hides the book. Access denial or rate limiting halts provider polling until restart.

**Study recent minutes** examines the first instrument over the prior 21 calendar days. Six complete regular sessions are the minimum. The two latest sessions are diagnostics, the prior session is calibration, and earlier eligible sessions are training. Arrival times are modeled. Check for missing sessions and corporate actions separately. This exploratory report has no deployment authority.

Under **Sources → Session health & local storage**, clearing the cache stops polls, removes the downloaded archive and clears the reader. The separate paper account, original files and local evidence log remain. Close the console with Ctrl+C to end the session. The controls are intended for one trusted Windows user.

No real-money order routing, public deployment or investment recommendation is included.
