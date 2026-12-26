# Reproduce the verification

Use a fresh writable release extraction. Run the disposable harness on Linux as a non-root user with Python 3.12, uv, PostgreSQL 16 binaries in PATH, Node.js, playwright-core, Chromium and curl. The scripts use local ports 55386, 18133 and 18134. They manipulate disposable accounts, including kill, restart, token rotation and reset. Never point them at an existing service.

```sh
uv sync --locked
npm install --no-save --package-lock=false playwright-core@1.66.1 axe-core@4.14.1
export CHROMIUM_PATH=/path/to/chromium
CHECK_A11Y=strict uv run bash checks/release.sh
```

The script creates a temporary, password-protected cluster on loopback. It runs Ruff, pytest, a SQL constraint check, the portable terminal with site packages disabled, the restricted API and worker, two browser walks, a small load probe and an encrypted restore into a second database. It stops the private services and cleans up the temporary cluster and throwaway key on exit. The local demo database and screenshots are under artifacts in the disposable extraction.

The browser checks visit every view at 1440, 640, 390 and 320 CSS pixels, including keyboard navigation in the narrow shared view. They exercise local feed loss, scheduled paper execution, persistent kill, recovery, refresh after reconnect, submission and JSON downloads. The load probe samples 100 ordinary reads and 25 cached study reads from five clients during one study and times 60 consecutive replay minutes. The five HTTP clients share a separate process so CPU work in the local replay cannot stall the client interpreter. Each request is timed through receipt and decompression of its full body. The probe rejects missing samples and checks that all five clients overlap the replay. Each minute builds 20 distinct synthetic stock snapshots and checks 40 five- and fifteen-minute predictions. Four seeded panels are confined to this check. The dashboard still queries the five-stock fixture. Timings separate features and prediction, then include SQLite persistence for 2,400 synthetic forecasts. They exclude live ingestion, provider delays and production issuance. It also times 100 separate 2,000-word rule extractions. The probe runs at accelerated speed and cannot establish sustained service targets.

For Python tests alone use `uv run pytest -q`. Without TEST_DATABASE_URL the PostgreSQL checks skip. Use a new database ending in _test. Set CYBER_TEST_TEMP_CLUSTER=1 only for an isolated throwaway cluster where the two database role names do not already exist. The suite creates test credentials, simulated approvals and test journals. Recreate the test cluster between acceptance runs.

## Private desk and Windows

The release harness includes a third browser walk using a temporary home directory, a local RSS fixture and a daily CSV. No provider calls or account are needed. To add a reproduction of the pinned daily study, set ARCHIVE_INPUT to the absolute path of an authorized copy before running the harness. A wrong archive must fail. The research archive is excluded from releases.

To build the Windows x64 edition from a clean checkout, run the following from the repository root. Use the official CPython 3.13.17 embedded x64 download. Place the pure Python wheels websockets-16.0-py3-none-any.whl and protobuf-7.37.1-py3-none-any.whl beside the embedded runtime ZIP. Their SHA-256 digests are pinned in deploy/windows.py. The builder includes the Python modules and licenses, rejects a digest mismatch, includes the runtime license, verifies every file in a new extraction and uses an isolated desktop self-check on Windows.

```sh
python -m deploy.windows /path/to/python-3.13.17-embed-amd64.zip /path/to/new-build.zip
```

On a Windows x64 test PC, extract to a writable local folder, run Check-Windows.cmd and record the runtime and verdict. Exercise each launcher, including a duplicate attempt with a running virtual account. Check Start menu installation and relaunch, then confirm that the same ledger survives restart. Test the optional Compose launcher only with a new project volume. A Linux extraction test cannot establish Windows executable or shortcut compatibility.

## Desktop diagnostics for 2.2.1

The Windows command passes `--report` to `deploy.check_desktop`. In an extracted distribution, a non-Windows host can exercise the portable subset using Python 3.13 with site packages disabled. Its result must be PASS_LOCAL_ONLY, with Windows-specific recovery marked NOT_RUN. The command starts and stops a new simulator in a temporary directory. Its workload uses the same synthetic panel as the shared benchmark. Both the desktop and shared browser scripts exercise the equity chart. The local script additionally checks an offline transition, a second tab, all 16 backtest identities, paper journal verification and CSV amounts.

## Version 3.0 forecast checks

Run `pytest tests/test_outlook.py` for price and transport checks, and `node checks/outlook.mjs` for the disconnected browser exercise with synthetic access and expiry events. The release harness includes both. With an authorized copy of the project's existing pinned archive in ARCHIVE_INPUT, `python -S -m checks.outlook_archive` repeats the 20-equity monthly comparison through December 2020. It prints counts only. See [the forecast guide](../docs/FORECASTS.md) for the interpretation. The new Windows self-check tests all five horizons on three fictional series. No provider credentials are read during verification.

## Version 3.1

Run the tests with uv sync --locked, including the development group. tests/test_stream.py uses a disposable localhost certificate, a real TLS WebSocket pair and synthetic Protobuf frames. No external provider access is required. The desktop self-check tests the stream decoder without making a connection. Check-Connection.cmd performs a separate optional request for the public directory. To test real prices, use an authorized account on Windows during a regular session, confirm that the banner has a recent price, switch the equity, disconnect and reconnect the network, and check the timestamp and history limitations. Avoid sharing tokens or screenshots of market data.
