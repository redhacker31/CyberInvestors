# CYBERINVESTORS 4.3 for Windows x64

25 December 2026

## First run

Extract the entire ZIP to a new writable folder. Run **Check-Windows.cmd** first. It checks package integrity and includes an offline synthetic NSE snapshot test. Use **Start-CyberInvestors.cmd** to open the [integrated workstation](WORKSTATION.md). It starts with [NSE Direct](NSE-DIRECT.md) even if you have an existing export. Run **Check-NSE.cmd** with internet access to test the delayed public quotes, historical bars and monthly calculations. The offline check also tests all five public estimate windows on fictional data. A one-time connection check cannot verify intraday estimates. Use **Start-Demo.cmd** for offline simulation.

For the free FYERS API plan, run **Check-FYERS.cmd**, then open **Connections → FYERS Standard** in the unified workstation and [sign in](FYERS.md). The Windows check tests the packaged SDK digest and incomplete-candle rejection offline. Verify live ticks separately during a session with your own login.

Use **Start-Live-Forecasts.cmd** for an existing feed or **Start-NSE-SFTP.cmd** for the paid NSE CM01 service. Follow [the NSE guide](NSE.md) for history and setup. The previous broker connection has moved to **Start-Upstox-Forecasts.cmd**. [Forecast details](FORECASTS.md) cover the horizons and archived results. Keep credentials private.

Open **Connections** inside the app to switch sources or enable recording. The standalone launchers remain available. Keep the console open and stop the app with Ctrl+C. If necessary, copy the full address printed there into a browser on this PC.

The check verifies the packaged files, exercises a missing update and stale quote, and starts the private desk and simulator in a temporary folder. On Windows it also tries an encrypted round trip on a disposable account. If any check fails, keep the previous installation and account intact. An embedded manifest can detect accidental changes. It cannot establish who supplied a copy.

The paper replay uses virtual INR and simulated prices. To read the results without starting a server, open [the sample report](../sample-report/index.html). The private reader starts offline. Reading a file requires permission to use it. Downloads, online headlines and provider snapshots are separate choices. No real orders can be placed.

## What changed in 2.2.1

- **Account verification.** The simulator recomputes cash flows and fees from quantities and prices. Startup and backup validation replay all control actions from the initial balance. Missing versions, unexpected state changes and inconsistent open positions stop verification. This check detects inconsistencies. It cannot prove the origin of a file.
- **Portfolio analytics.** Select **Verify ledger** in the local edition to check the active account. The result includes all recorded actions and the current replay's fill count. An interrupted check leaves the paper account unchanged.
- **Backtesting and Portfolio analytics.** Select a point on the chart or use the minute slider with Home, End or arrow keys. Realized net change includes both sides of each closed trade. Open change includes paid entry costs and excludes future exit costs. Drawdown uses the same pre-charge peak as the paper risk check.
- **CSV export.** The local edition offers a completed-trades CSV whenever a round trip has closed. Timestamps are UTC in CSV and IST on screen. Monetary columns are INR. The two views keep their own separate results. The shared edition retains its permission-checked exports.
- **Connection state.** The local terminal checks for changes in other tabs. Losing its connection stops automatic steps and hides the old account. A failed request is never replayed automatically. Verify the current version before resuming. Hiding a tab stops autoplay.
- **Startup and delivery.** The synthetic study is compressed for clients accepting gzip. Account state and credentials stay out of that cache. The shared backend checks active rights before serving either representation.

### Running the PC check

Check-Windows.cmd writes a new file to `artifacts/checks`. The JSON includes the release revision, operating system family, Python version, step results and elapsed times. It omits usernames, local paths, access tokens and the user's ledger. It stays on your PC. If Python itself cannot start, there may be no report. Review the console message in that case.

The check exercises one synthetic buy, a conflicting version, a stop, forbidden advancement and a restart. On Windows it also tests account recovery under the current profile. It scores 2,400 predictions over 60 accelerated minutes and requests a cached study 25 times from five local clients. A timing result of REVIEW means a short-test target was missed. The desktop test excludes live data and the PostgreSQL worker. It does not measure one hour of continuous operation.

### Upgrading from an earlier version through 3.2

Use a separate folder. The optional installer uses a separate 4.3.0 directory and two Start menu entries. The standalone desktop stores its account next to the app. To keep the old account, close the old server, run Backup-Paper.cmd there and keep that folder intact. Before the first launch of the new standalone terminal, copy the closed, complete source database `artifacts/desktop/account.sqlite3` into the matching empty location in the new folder. Do not replace an existing file. If SQLite journal or WAL files are present, use a verified snapshot instead. The private simulator already uses its own shared Windows profile location. Never put one account into the other's location. A stopped account must remain stopped after reopening. Verify the journal in Portfolio analytics.

For the optional shared backend, drain the queue, back up the database and stop the old worker before replacing the application code. Earlier issued documents remain unchanged. A queued job created with an older protocol version must be resubmitted using the new template.

## Original v2 requirements and remaining offline limits

The original [verification register](verification.csv) records 54 requirements demonstrated offline and 6 partially verified. The ten added demonstrations are scoped to the original fixture tests. Their results establish neither live-data performance nor trading suitability.

| Requirement | What the offline check demonstrates |
| --- | --- |
| FR-002 | Missing, conflicting and malformed updates prevent scoring until a complete matching history is rebuilt. The bundled simulation checks all 3,000 minute bars before startup. |
| FR-005 | Ten labelled headlines test issuer ambiguity, contract periods, changed units, conditions and unsupported figures. Evidence spans identify the reported text. No consensus is inferred. |
| FR-018 | All instruments use the same windows. Overlapping outcomes, including the execution margin, are removed. A sealed test window stays unopened. |
| FR-025 | System monitoring separates stale inputs, missing predictions, numerical failures and feature or outcome changes. Only matured observations contribute to loss. |
| FR-026 | The isolated recovery drill rejects a truncated backup and checks the restored database, including model artifacts and the paper journal. Expiry removes cached text and retains counts. |
| FR-033 | A single confirmed whole-share split can be applied with the factor known at the relevant cutoff. Conflicting or late evidence excludes the crossing. This is a synthetic policy. |
| FR-043 | When training rights expire during a job, no model or results are published. The audit record preserves the source, run ID and failure. |
| NFR-008 | A request ID connects a simulated fill to its forecast, decision, timing and input record. Structured timing logs exclude tokens, raw URLs and search values. |
| NFR-012 | Expired acquisition and export rights deny those operations independently of display permission. Real provider agreements remain separate. |
| NFR-014 | Diagnostic reports distinguish observed coverage and calibration from the target interval. Synthetic results remain ineligible for promotion. The [historical study](TRIAL.md) is inconclusive. |

### Six checks still requiring another environment or observation

| Requirement | Evidence available | What remains |
| --- | --- | --- |
| NFR-003 | 60 accelerated minutes across 20 stock histories and two horizons, 2,400 persisted forecasts, five API clients and a separate worker | A sustained hour on the reference machine with real timing and ingestion. The API clients used the five-stock fixture. |
| NFR-004 | Tests at 10 seconds for quotes, 15 for heartbeat and 90 for completed candles, including closed sessions | Observe scheduled uptime and provider availability separately. No uptime percentage is claimed. |
| NFR-006 | Access checks, token expiry, redaction, escaped headlines and loopback deployment | Independent security review. No external deployment is included. |
| NFR-009 | Keyboard and failed sign-in checks, automated accessibility scans and four viewport widths down to 320 CSS pixels | Native Windows screen reader and browser zoom review. |
| NFR-011 | Timed restore of an encrypted database to an empty test database with the stopped account retained | Repeated scheduled recovery on the intended host, including a real interruption. |
| NFR-013 | Clean extraction, bundled library checks, repeat installation logic, corrupt file rejection and local server startup on Linux | Windows executable, profile encryption, shortcut creation and Docker Desktop operation on Windows. |

No authenticated provider feed, licensed corporate action feed or prospective intraday trial was used. The optional archive is excluded from the ZIP. The current build performs no hosted deployment and installs no background task.

## Paper account backups

Close the simulators and run **Backup-Paper.cmd** in the copy you use. It checks the paper journal, writes a separate dated snapshot for each account it finds and checks the encrypted contents. Backups go to `%LOCALAPPDATA%\CyberInvestors\backups`. These files are designed for the same Windows profile and machine. This does not protect against loss of the whole PC or profile. The shared PostgreSQL database, downloaded sources and account tokens are excluded.

To inspect a snapshot, drag your own `.cipaper` file onto **Review-Backup.cmd** and confirm. Windows creates an unencrypted review copy in a new folder under `%LOCALAPPDATA%\CyberInvestors\recovery`. Keep it private. The recovery tool leaves both active accounts untouched.

If an account has been lost, close both servers first. Check the backup time, version and stopped state against the latest known record. Preserve any existing files. Only use a reconciled copy when no later kill, cash change or fill is missing. The standalone account belongs at `artifacts\desktop\account.sqlite3` in the copy you use. The private simulator belongs at `%LOCALAPPDATA%\CyberInvestors\private\simulator.sqlite3`. Keep these accounts separate. If in doubt, leave the snapshot in its review folder.

The shared backend has its own [upgrade and recovery procedure](OPERATIONS.md). A new build does not automatically import a previous desktop account.
