# Operating the integrated edition

## Native installation

Use Python 3.12, uv, PostgreSQL 16 and a new database on a private local cluster. Set DATABASE_URL in the environment to its migration owner. Do not put credentials in shell history or the repository. Run the following from the repository root.

```sh
uv sync --locked
uv run python -m nifds.manage migrate
uv run python -m nifds.manage seed
uv run python -m nifds.manage token --role owner --launcher
```

Use the admin shell only for database administration. Set distinct strong API_PASSWORD and WORKER_PASSWORD variables and run `uv run python -m deploy.provision` once as the cluster administrator. This creates or updates the two dedicated cluster logins. Do not run it on a shared cluster. The automatic Compose setup performs the same steps. For native service startup use two terminals with separate DATABASE_URL values pointing to the same database.

| Login | Command |
| --- | --- |
| nifds_worker | `uv run python -m nifds.worker` |
| nifds_api | `uv run uvicorn apps.api.main:app --host 127.0.0.1 --port 8000 --no-access-log --ws-max-size 8192` |

Use a single API process. The server pauses a RUNNING account on startup. It preserves PAUSED and KILLED. The worker uses a transaction lock and a 45-second lease. It publishes a bundle only after checking status, permission, version and lease identity. After an expired lease the next worker fences the old result, records failure or acknowledges cancellation. Start a new study explicitly if needed.

## HTTP reference

The [OpenAPI contract](contracts/openapi.yaml) describes the 24 public operations. The server generates its implemented schemas at /openapi.json. All /v2 HTTP operations require a bearer token. Request IDs are UUIDs. POST requires an Idempotency-Key of 8–128 printable non-space ASCII characters. Keep the same key and body when retrying a lost response within 24 hours. A new request ID identifies the retry. A stale expected_version or different body with the same key returns 409. Refresh the resource on version conflict. Only authenticated writes reserve a key. The local rate budgets are 600 reads per minute with a burst of 60 per second, two new study requests, ten ordinary writes and 180 clock updates per minute. Paper controls have a separate path so a busy client can still stop replay.

| Method | Path | Behavior |
| --- | --- | --- |
| GET | /healthz | Process probe |
| GET | /readyz | Migration ledger and fixture checks |
| GET | /v2/instruments | Current or historical identity search |
| GET, PUT | /v2/watchlists/default | Read and replace the principal's ordered list with version checks |
| GET | /v2/market/bars | At most 1,000 minute slots, UTC, end exclusive, as-of revision, explicit gaps |
| GET | /v2/market/context | SIM five-minute coverage, breadth and sector comparisons |
| GET | /v2/events | Disclosure versions available at the requested cutoff |
| GET | /v2/events/{event_id} | Linked versions. Add include_analogues=true for prior mature 15-minute outcomes |
| GET | /v2/forecasts/latest | 5 or 15 minutes. Expired or offline delivery withholds the prediction |
| GET | /v2/forecasts/{forecast_id} | Immutable issue, decision and evidence |
| GET | /v2/forecasts/{forecast_id}/export | Grant-checked JSON with evidence |
| POST | /v2/research/runs | Submit a supported protocol, returning 202 and Location |
| GET | /v2/research/runs/{run_id} | Read private run status and progress |
| POST | /v2/research/runs/{run_id}/cancel | Cancel a queued run or request cooperative cancellation |
| GET | /v2/research/runs/{run_id}/export | Verify artifact and permissions, then export redacted JSON |
| GET | /v2/models | Filter by status or deployment scope |
| POST | /v2/models/{model_id}/promote | Owner only. Requires matching version, prior champion, compatible passing final evaluation and reason |
| GET | /v2/paper/account | Recorded cash, marked positions and replay state |
| GET | /v2/paper/orders | Simulated order history for the current account |
| GET | /v2/paper/risk | Shock loss and exposure with stale values withheld |
| POST | /v2/paper/control | START, PAUSE, KILL or owner RESUME with expected_version and reason |
| GET | /v2/audit/events | Owner history with restricted details |
| GET | /v2/system/status | Worker heartbeat, offline dataset and disabled live feed |

The authenticated browser also uses internal /terminal endpoints. Fetch /terminal/protocol?kind=ABLATION&minutes=5&minutes=15 for an executable request body. POST it unchanged to /v2/research/runs. Configuration digests use RFC 8785. Only the versioned SIM dataset, seed 42, five specified instruments, fixed costs and windows and MARKET_BASELINE or EVENT_ADJUSTMENT are accepted. The OpenAPI planning example is illustrative. /terminal/history lists the current principal's latest jobs. /terminal/state and /terminal/study provide the synthetic clock and deterministic view data. /terminal/advance performs STEP, CONFIG, RESET, NEWS or STALE with an expected version and an idempotency key. No endpoint accepts broker orders.

TRAIN fits and validates a family. EVALUATE adds later diagnostics. BACKTEST adds 1, 9 and 18 bp cost scenarios. ABLATION runs both families with identical dates and costs. All generated evaluations remain INCONCLUSIVE for deployment. A controlled rollback uses the same guarded promotion path. Model review changes registry state only. Offline paper replay uses a pinned synthetic model and cannot switch to a live service.

## Replay examples

* Query SIM.A events with as_of 2026-12-09T03:55:46Z. Repeat at 04:21:46Z to see the correction. News buttons switch the local simulation to the market-only study.
* For DEMO.A compare the 05:29 bar on 9 December 2026 at 05:30:03Z and 05:32:00Z. The close changes from 1,000.00 to 999.95. The earlier query remains reproducible.
* Historical issue 11111111-1111-4111-8111-111111111111 returns 62% up, 7 bp expected gross, 9 bp estimated costs and WATCH. The issued 895 remaining seconds are frozen. A latest read after expiry shows zero remaining seconds. No prior issue returns 404 and a 30 or 60 minute serving request returns 422.
* The scanner compares each stock with its other sector members over a common window. Breadth is suppressed below 80% coverage. The scanner uses equal-weight five-minute realized volatility with training-only thresholds. See MILESTONES.md for flag priority and news fallback. Relative volume stays empty without 20 prior sessions. The ordinary desktop heatmap uses session-open returns.

The read-only stream uses /v2/stream on the same loopback origin. Authenticate in the first text frame and subscribe in the second within five seconds each. Only paper, health, context and forecast topics are permitted. The server sends SYNC, ordered coalesced INVALIDATE frames and five-second heartbeats. The client refreshes via HTTP and reconnects after a gap, changed session, reset or 15 seconds of silence. No control frame is accepted. Keep credentials out of URLs and browser storage.

## Backup, upgrade and recovery

Stop new writes, pause the paper clock, and wait for running studies to finish. The following small-database utility requires the locked developer dependencies, pg_dump and pg_restore 16 in PATH, and native local access to PostgreSQL. For the Compose installation the database port stays private. Use an administrator environment with internal database access. Keep the .env and encryption key in separate protected storage. The backup utility holds the database dump in memory.

```sh
uv run python -m deploy.backup keygen --key ../private.key
uv run python -m deploy.backup save --key ../private.key --archive ./artifacts/backup.enc
uv run python -m deploy.backup restore --key ../private.key --archive ./artifacts/backup.enc
uv run python -m checks.recovery
```

Create the archive folder first. Key generation is a one-time operation. Use a new archive path for each backup. Set DATABASE_URL to the source and RESTORE_URL to a fresh, isolated empty database ending in _restore. Keep the source quiescent through the comparison. Restore verifies the encrypted archive before invoking pg_restore inside one transaction. It omits cluster roles, ownership and grants. Re-provision the restricted logins separately after verification. Do not reuse a restored API token until ownership and revocation history are reviewed. If newer kill events or permission changes cannot be ruled out, keep service isolated and block new exposure pending owner review. The check compares the active account, ledger, market bars, grants, audit, issues, evaluations and research bundle digests. A successful comparison applies only to the captured snapshot.

The synthetic source has no licensed text retention schedule. Revocation blocks the related use. Preserve historical accounting and issue records. Database owners may prune expired idempotency rows during maintenance. Check disk growth in repeated simulations. Plan a restore before attempting to roll back a schema upgrade. Never alter applied migrations.

## Verification

See [checks/README.md](../checks/README.md) for the disposable test harness. It exercises the authenticated terminal, desktop and database. Run only against fresh test data.


## Upgrading from 2.1

Stop submissions, drain the queue and take a verified backup before migration. Stop the previous API and worker. Run migrate, seed and deploy.provision in that order, then start the new services. Migration 006 leaves previous registrations without a support policy. Historical exports remain readable. Existing queued jobs cannot run under a changed study protocol. Recreate them from the current template if appropriate.

The 2.2 worker requires an unopened registration with the expected metric, comparator, split, configuration and screening floors. The documented research floors are 60 days, 100 event clusters and 95% paired coverage. This synthetic dataset cannot meet them. Neither application role can open the final period. A database-only test simulates first access, after which the registration cannot be edited and the same dataset and exact final window cannot be opened twice. No final scoring endpoint is provided.

Policy sim-close-3 reserves sector and gross exposure, fees and cash across same-minute decisions in descending score order. A next-close recheck can reduce each order. The separate quote example uses two simultaneous buys and a five-share cap at one quote. All checks use integer paise. Neither profile has any live order path.

## Scheduled recovery checks for the shared database

For a small local deployment, configure the scheduler on the database host to run the following command during a quiet nightly window, with the source connection and key available only to the backup user. The command writes a distinct UTC-dated file and leaves earlier archives intact. No task is installed automatically.

```sh
uv run python -m deploy.backup nightly --key ../private.key --folder ./artifacts/backups
```

Once a month, use the latest successful backup in the isolated restore procedure above. For the live comparison, capture a new backup while the source remains paused through the drill. Record the source cutoff, simulated interruption, verified recovery time and evidence digest. An older archive needs a comparison to the corresponding historical snapshot. Never use the production database as a restore destination. Target a maximum 24-hour data gap and four hours to restore. Escalate mismatches and leave the recovered instance isolated.

By default the desk keeps enabled headlines in memory for up to 600 seconds per RSS response and 360 seconds per company response. Quote snapshots expire after 15 seconds and only eligible quotes up to 10 seconds old are shown. It keeps no historical hot quote store. Keep permitted research and audit evidence for one year under the project policy, subject to shorter required source restrictions. Check the applicable agreement before enabling a feed, exporting or scheduling backups. Clearing the private cache removes the downloaded archive and volatile feeds. It preserves the separate paper accounts and evidence log. No automated deletion of backup history is enabled.
