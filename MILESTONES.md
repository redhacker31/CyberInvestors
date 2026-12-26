# CYBERINVESTORS 4.3 · Public direction estimates

25 December 2026

[NSE Direct](docs/NSE-DIRECT.md) adds five fixed momentum estimates to the existing delayed data view. Reference times, target times, evidence and missing-data reasons appear in the workspace. The archive comparison shows weaker results than always predicting a rise at every monthly horizon. Intraday behavior was verified with simulated quotes only.

# CYBERINVESTORS 4.2 · NSE Direct

25 December 2026

The Windows workstation opens [NSE Direct](docs/NSE-DIRECT.md) for delayed equity and index quotes without credentials. Daily candles and session statistics are separate from forecasts. Check-NSE.cmd checks public connectivity. Start-Demo.cmd opens the offline workspace.

# CYBERINVESTORS 4.1 · FYERS Standard

25 December 2026

The Windows terminal connects to personal FYERS market data through a sandboxed Web SDK and read-only historical APIs. The [connection guide](docs/FYERS.md) separates offline checks, public network access and live account verification.

# CYBERINVESTORS 4.0 · Unified workstation

25 December 2026

One launcher connects the market dashboard, file and news reader, chart studies, forecast journal, paper accounts and research tools. See the [workstation guide](docs/WORKSTATION.md) for data boundaries, upgrades and verification.

# CYBERINVESTORS 3.3 · Audit repairs and local scoring

24 December 2026

See [the release notes](docs/RELEASE-3.3.md) for the fifteen priority fixes, recovery controls, provider limits and verification procedures.

# CYBERINVESTORS 3.2 · Broker-independent NSE input

24 December 2026

The default forecast launcher watches authorized CSV or CM01 files. The separate NSE downloader uses the subscriber’s OpenSSH setup for one-minute CM01 snapshots. Generated packet tests, local OpenSSH transfers and a browser check exercise this route without contacting a broker. NSE production credentials and native Windows execution were unavailable. The forecasting model is unchanged. See [NSE connections](docs/NSE.md) for history requirements and validation steps.

# CYBERINVESTORS 3.1 · Read-only streaming

24 December 2026

The Windows launcher checks Upstox exchange access before starting live mode. It offers optional Windows profile encryption after a successful response. The price feed is separate from the five forecasts, which retain the original direction-3.0.0 model and its limitations. The public directory and both index identifiers were checked. The streaming tests use synthetic frames on a local TLS connection. An authenticated, live market session and a native Windows check remain outstanding. See [the setup guide](docs/FORECASTS.md).

# CYBERINVESTORS 3.0 · Personal forecast dashboard

23 December 2026

A separate local app reads NSE equity and index data through Upstox and displays all five requested horizons. Its disconnected demonstration uses generated prices. [Forecast verification](docs/FORECASTS.md) covers the technical checks, archived comparisons and open live validation. The earlier 60-item register below refers to the original v2 requirements.

## Historical record · 2.2.1


23 December 2026

Version 2.2.1 checks the entire paper journal during startup and recovery. A copied 2.2 desktop account with 26 actions, three fills and KILLED state reopened unchanged. A separate shared database upgrade ran twice, retaining 3,002 bars, six issued forecasts, one fill, a stopped account and a revoked export permission. The browser harness reconciles the 16 complete backtests, verifies CSV results, moves the chart cursor by keyboard and checks recovery from a local disconnect. No live or native Windows result is inferred.

This local build merges the 2.1 offline acceptance branch at 77d509e with the private desk and Windows work. The [evidence register](docs/verification.csv) maps all 60 requirements to checks. It records 54 demonstrated in the offline scope and 6 with partial evidence. [The Windows release notes](docs/WINDOWS-RELEASE.md) cover all 16 earlier gaps. Offline status describes the stated fixtures and does not establish live capability. The earlier 2.1 evidence below is historical.

- All 3,000 built-in bars must pass a session continuity check. The completed-study panel separates feed failures from feature and outcome alerts.
- A research job can publish only with valid storage and training rights. The evidence log links each simulated fill to its request and decision.
- The desktop and the shared backend reserve cash, estimated entry costs and exposure for simultaneous paper decisions. A replay cannot be reset with holdings. The synthetic event comparison uses only outcomes observable before the event cutoff. Missing training references hide attribution.
- A separate quote replay illustrates how two four-share buys consume only five eligible shares. The replay charges the fee once, cancels three shares and ignores a repeated quote. It does not change the paper account.
- Migration 006 locks trial records. New runs compare identical case hashes, preserve model support and disclose worker time. A first-access test uses a disposable administrator with no access to final labels through the application. The [retired daily archive study](docs/TRIAL.md) is a separate historical reproduction with inconclusive evidence.
- Upgrading a copy of 2.1 twice preserved 3,002 bars, six issued documents, the ledger, one simulated fill, KILLED status and revoked export rights. The new installer was checked for repeatability and corrupt files in a temporary folder on Linux.
- The private reader starts offline. RSS, archive downloads and the read-only provider session are optional. Quote and news failures are tested with local fixtures. Follow [the check instructions](checks/README.md) for reproducible testing.

Native Windows and Docker execution, live provider entitlement and market supervision, the sustained reference benchmark and independent accessibility and security assessments remain open. No real order route, hosting or model promotion was enabled.

---

## Historical record · CYBERINVESTORS 2.1

23 December 2026 · The previous shared API snapshot was bfb8279. Its ancestors include the original backend, portable research, event comparison, virtual account and 15-view terminal. The integrated edition keeps that lineage. The archive records its own release revision in REVISION.txt.

## Release decision

Use this build for local synthetic research and paper simulation. Licensed forward operation and production acceptance remain open. An eligible real-world champion has not been established. The full [60-row register](docs/verification.csv) separates checked offline behavior, partial requirements and the deferred analogue extension. Its entries map to source tests and evidence. The original requirements matrix remains intact.

| Stage | Evidence checked | Boundary |
| --- | --- | --- |
| P0 · Feasibility | Profile restricted to offline sources, deterministic samples and no spending or brokerage integration | No provider selected or purchased |
| P1 · Ingestion | Five migrations, repeatable seed, grants, revision, membership, gap and CSV quarantine checks | No external feed, official calendar or corporate action service |
| P2 · Baseline | Causal cutoffs, session purge, logistic and ridge fits, calibration, quantiles, four research horizons, worker leases and repeatability | Synthetic diagnostics only. Final research day reserved |
| P3 · Events | 40 SIM clusters and 88 versions plus one DEMO.A example. Duplicates, corrections, simple materiality, sector exclusion and market fallback | Two template types, a dispersion proxy, less than 20 days of history |
| P4 · Simulation | End-to-end 150-minute clock over two sessions. PostgreSQL and laptop accounting reconciled, including restart, kill, owner resume and shock handling | Next-close execution and volume proxy. No quote depth or live fills |
| P5 · Interface | All 24 HTTP operations, authenticated WebSocket, watchlists, reports, 15 views in both editions and restricted logins | Single local API process, one shared virtual account, no public hosting |
| P6 · Assurance | Clean Linux environment, browser tests, model rollback fixture, upgrade, load probe and encrypted restore | Native Windows, Docker runtime, independent review, production hardware and licensed forward observation remain unverified |

## Recorded checks

* The original 34 tests passed on a disposable PostgreSQL 16.2 cluster before changes. The integrated suite passed all 50 tests with both restricted logins enabled. Ruff lint and format passed. FastAPI's test client emitted one Starlette dependency deprecation warning concerning httpx.
* The previous ZIP was used to create a database with the original three migrations. After revoking export, two migration and seed cycles preserved that revocation, the frozen forecast and 3,002 market records. SQL rejection checks for null targets and invalid probability sums passed.
* The low-friction 15-minute event replay produced 450 immutable issues and 14 fills across 134 clock advances after warm-up. The full sequence, final balance and peak matched the laptop engine. The comparison caught and resolved pre-fee versus post-fee peak accounting and ties in simultaneous exit ordering.
* Chromium visited 15 views at 1440 and 390 pixels in each edition. The shared narrow test used keyboard activation. Disconnect and reconnect, status refresh, watchlist update, study submission, JSON exports, next-minute execution and controls passed. The portable test also exercised disconnected news and stale prices.
* Test-only registry approvals in a disposable cluster verified promotion, conflicting expectations, replacement and rollback. The actual study worker labels its synthetic evaluations INCONCLUSIVE. The fixture approvals are never part of seeding or installation.
* A load probe with five clients during one research job recorded 45.187 ms p95 for 100 mixed reads. At the same time, 100 batches of 40 model evaluations on prepared inputs recorded 0.939 ms p95 per batch. This was a short Linux development run with five synthetic stocks. It excludes feature construction, feed and text latency. The 20-stock reference workload and production service objectives remain unverified.
* A private temporary encryption key protected a PostgreSQL archive. The restore into another database retained KILLED and one simulated fill. Source and restore digests matched for the journal, account, grants, audit, market bars, forecast documents, risk records, registry and research outputs. The test discarded its databases and key on exit.

## Research finding

For the fixed 105-minute fixture, the 9 December diagnostic produced the following log losses. Smaller values are better. The event extension did worse at every tested horizon. These are synthetic engineering checks with overlapping examples.

| Horizon | Market only | Market plus news | Examples |
| --- | ---: | ---: | ---: |
| 5 min | 1.0399 | 1.0428 | 425 |
| 15 min | 1.0525 | 1.0714 | 375 |
| 30 min | 1.0794 | 1.1726 | 300 |
| 60 min | 1.1600 | 1.3675 | 150 |

## Reproduce

Use [the verification instructions](checks/README.md) from a clean extraction. The tested host used Python 3.12.16, PostgreSQL 16.2, uv 0.13.15 and headless Chromium on Linux x86-64. See [the operator guide](docs/OPERATIONS.md) for database roles and recovery. The release consists of application sources, the lock file, launchers, migrations, fixtures, tests, reports and documentation. Runtime accounts, credentials, virtual environments and provider data are excluded.

## Offline follow-up · FR-034 and FR-035

The laptop scanner now shows five-minute peer returns, coverage, breadth and the market regime. Both editions require six matched closes and at least 80% coverage. Rule sim-matched-rv-3 measures the square root of the sum of five squared equal-weight minute returns. It calibrates the 10th and 90th percentiles on 1–7 December only. Replay starts on 9 December. A missing window or zero scale gives UNKNOWN. With a usable scale the priority is abnormal data, material event, volatility extremes, then five-minute mean stock return divided by the volatility scale with trend cutoffs of ±1. The general forecast remains in use.

A synthetic contract is material at 3% annualized revenue scale. Only same-session available versions count. Corrections replace earlier facts. The shared snapshot stores component flags, thresholds, training digest and event version IDs. The laptop drops news flags on disconnect. The shared terminal hides the combined label during a simulated disconnect. There is no exchange halt feed. The short fixture still cannot supply 20 prior sessions for relative volume.

36 replay and API checks passed on an isolated PostgreSQL cluster. Tests include insufficient history, 3/5 and 4/5 coverage, simultaneous flags and five laptop/API comparisons across the first release and correction. Earlier evidence above describes the integrated 2.1 build.

## Offline follow-up · desktop restart protection

A separate exclusive SQLite transaction guards startup for each local account before fitting or restart recovery. A duplicate launch now exits without touching a running ledger. The guard file does not contain the account. Keep the account on a local filesystem with SQLite locking. The desktop tests verified rejection while RUNNING, isolation between folders/accounts and reacquisition after abrupt process exit in a path with spaces. The suite passed 53 tests on Linux with Python 3.12 and disposable PostgreSQL. Native Windows remains unverified.

## Shared controls · FR-042

A browser run timed out after Start while waiting for the first fill. The terminal could present a newly rendered Step while the prior request was still busy and silently ignore the click. Both editions now disable controls during pending actions, including across refreshes. The regression check forces a busy re-render. The subsequent shared browser walkthrough completed Start, Step, fill, kill, resume, pause and export. Both editions passed 30 layout checks each.

## Offline release decision · NFR-003 and P6

The revised probe generates 20 distinct synthetic price histories using four independent seeds. At each of 45 eligible minute closes it rebuilds features and validates 40 forecasts, covering both 5 and 15 minutes. The test rejects a late bar and compares anchored snapshots with the full causal replay. No import permissions or shared symbols changed.

On the Linux development host (AMD EPYC 9V74, 9 visible CPUs via nproc, 9.7 GiB visible RAM), p95 was 8.489 ms per 40-output batch including features and 91.05 ms across 100 mixed API reads from five clients. The separate worker was still running at the last prediction. These are short accelerated measurements. The API served its normal five-stock data. This excludes provider ingestion, text, durable issuance, production hardware and sustained live timing.

Ruff lint and formatting passed. All 53 tests passed with one upstream TestClient deprecation warning. The SQL checks, both Chromium walkthroughs, stream recovery, study and issue downloads, and encrypted restore passed. Recovery preserved KILLED and one fill with matching digests. The browser environment required the installed headless Chromium binary instead of a system wrapper with a missing executable.

Deliver this branch as the synthetic offline edition built from 9fe9ea3. Parallel private feed development remains separate. All 24 HTTP operations are mapped. The verification ledger covers all 60 requirements with 36 checked offline, 23 partial and one deferred optional analogue extension. This completes the usable offline scope. See the ledger for remaining limits including native Windows and Docker validation, independent accessibility and security review, licensed data, larger historical trials, exchange execution detail and prospective observation. No live deployment or model promotion is approved.
