# CyberInvestors 3.3 for Windows x64

24 December 2026

Extract into a **new local folder**. Before running any scripts, compare the ZIP's SHA-256 with the value supplied separately with the download. Run **Check-Windows.cmd** and review its local report. Keep v3.2 and its backup until your account, balance, positions and stop state have been checked. Read [Windows upgrade instructions](WINDOWS-RELEASE.md) before copying any account files.

**Start-Live-Forecasts.cmd** watches your authorized NSE files without Upstox. **Start-NSE-SFTP.cmd** needs a licensed CM01 connection. Neither route supplies a subscription or a historical data set. **Start-Forecast-Demo.cmd** is fully synthetic. **Start-NSE-Journal.cmd** explicitly enables local storage for the folder feed. See [NSE setup, recording and split handling](NSE.md). All market connections are read-only.

## Priority issues from the v3.2 audit

| Item | Change | How to check it |
| --- | --- | --- |
| 1 | Stopped paper accounts can close positions without opening new ones. | Pause or kill a replay with positions and fresh prices. Choose **Close all at next replay price** and confirm. Check the sells, fees and unchanged stop state. A new replay requires a separate confirmation. Shared recovery requires an owner. |
| 2 | Source and CI cover Python 3.12 and 3.13. The Windows build bundles 3.13.17. | The Windows CI job checks a spaced path, self-test, profile encryption, restore and installer. Run the self-test locally. |
| 3 | Sample confirmation requires an explicit Yes. | Cancel the prompt. No report should be created. |
| 4 | Daily imports cap file count and streamed bytes, reject encryption and validate dates, headers and values. | Try a malformed or oversized test ZIP in the private desk. |
| 5 | A verified archive can replace a damaged cache using a temporary file. | Clear the cache to remove abandoned partial files. |
| 6 | Evidence logging runs separately from state updates, rotates at 2 MiB and records write failures as incidents. | A log write failure should leave the desk usable. |
| 7 | One PostgreSQL listener per API process receives revision notices. Shared reads recheck credentials, resync and cover listener outages. | Open several tabs. The service caps sockets at 32 per process and limits failed sign-ins. |
| 8 | Per-token budgets include POST validation failures and replayed requests. | Only emergency PAUSE and KILL actions bypass ordinary write quotas. |
| 9 | Context uses bounded history, valid final anchors and the latest known revision before quality filtering. | Repeating a context GET should create no stored snapshots. |
| 10 | Analogue searches use matching events in the prior 30 days and targeted bars. | Unrelated events no longer consume an arbitrary global 200-event page. |
| 11 | Pool acquisition failures and route failures are separated. | Match the request ID with the server log. SQL diagnostics omit query values. |
| 12 | Snapshot summaries use the latest actual timestamp. | Uneven symbol coverage cannot select an earlier final row by symbol order. |
| 13 | Minute studies validate the session grid, OHLC, volume, duplicates, split support and training classes. | Incomplete or malformed inputs block the study. |
| 14 | Secrets are restricted before writing. Backups sanitize PostgreSQL settings, stream the dump and verify authenticated encryption before restore. | Restore into an empty, separate database. Truncated archives must fail. Keep encryption keys separate. |
| 15 | The terminal escapes displayed strings and keys, including quotes. | Imported markup should render as text. The private and outlook dashboards build DOM nodes directly. |

## Data integrity and operating limits

- The simulator uses synthetic INR balances and integer paise. It cannot route live orders. A stale feed or missing next close blocks liquidation. Restore the synthetic feed before retrying. New SQLite accounts use WAL, read-only checks, action digests and periodic checkpoints. A hashed, versioned study snapshot preserves replay inputs for new accounts. Older accounts need a successful legacy replay before their first upgraded write.
- Migration 007 preserves earlier migrations and issued records. It adds immutable history, chained audit entries, trial guards, expiry cleanup and revision notifications. Recovery checks all application tables and recomputes the audit chain. New research artifacts and replay issues use canonical JSON hashes. Existing stored hashes are still accepted where required for compatibility. Keep the API on loopback. Cursors expire on process restart. The backend is designed for one API process.
- The worker reuses connections, renews its lease during processing and retries transient failures on fenced operations. A prolonged outage can still expire a lease. Check the job outcome before resubmitting.
- Private quotes can degrade independently. Select the instrument for minute analysis and pause RSS separately. Missing minutes break the chart line. A new trade does not repair missing candle history. Stale and closed sessions can suppress forecasts.
- The experimental direction model uses disjoint trends, variance scaling and intraday time of day. The dashboard includes median moves, log loss, Brier scores and confidence bins. Synthetic research calibration uses continuous temperature fitting and finite-sample intervals. The historical archive comparison in [Forecasts](FORECASTS.md) varies by horizon. It establishes no future accuracy. An optional, unencrypted local journal scores available observations only when refreshed.
- The package includes a signed manifest and a self-issued release certificate. This can detect accidental changes. An attacker replacing the entire package could replace its certificate too. Compare the external ZIP hash first. The signature is separate from Windows Authenticode. No private signing key is distributed.
- Optional Docker setup needs Buildx and registry access on first use. The bootstrap resolves image tags to immutable digests and saves them in the local .env. These are first-use pins. Review them and plan updates deliberately. The application containers have read-only roots. PostgreSQL needs its writable volume. Never share .env, journals, tokens, keys, downloaded feeds or backups.
- The included checks cover synthetic sessions, historical comparisons, local transport and isolated database recovery. Native Windows, Docker and an authenticated live exchange session require verification in their respective environments. See [the verification index](verification.csv) for remaining scope in the original requirements.
