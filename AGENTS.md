# CYBERINVESTORS

Use docs/contracts as the v2 design baseline. Keep live order routing out of this repository. Never commit secrets, provider data or local database files. Preserve point-in-time availability and immutable issuance history.

For project changes, run Ruff and the tests with a dedicated PostgreSQL test database where available. Commit work locally. GitHub pushes are paused at the owner’s request. Provide a runnable ZIP only when requested. Include the offline launcher, README, sources, migrations and fixtures. Exclude secrets, generated runtime data, virtual environments and local database files.
