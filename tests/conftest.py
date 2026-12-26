import os

import pytest


@pytest.fixture(scope="session")
def cfg():
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("Set TEST_DATABASE_URL for PostgreSQL integration")
    import psycopg

    from nifds.config import Settings
    from nifds.connectors.fixture import seed
    from nifds.db import connect, migrate

    if not psycopg.conninfo.conninfo_to_dict(url)["dbname"].endswith("_test"):
        pytest.fail("Use a dedicated database ending in _test")
    settings = Settings(database_url=url)
    for _ in range(2):
        with connect(settings) as db:
            migrate(db)
            seed(db, settings)
    return settings


@pytest.fixture(scope="session")
def roles(cfg):
    """Opt in only on an isolated, disposable cluster where creation of roles is safe."""
    import secrets

    import psycopg

    from deploy.provision import provision, worker_role
    from nifds.config import Settings
    from nifds.db import connect

    if os.environ.get("CYBER_TEST_TEMP_CLUSTER") != "1":
        pytest.skip("Cluster role provisioning requires a disposable test cluster")
    password = secrets.token_hex(24)
    other = secrets.token_hex(24)
    with connect(cfg) as db:
        if db.execute(
            "SELECT 1 FROM pg_roles WHERE rolname in ('nifds_api','nifds_worker')"
        ).fetchone():
            pytest.fail("Refusing to change an existing cluster role")
        provision(db, password)
        worker_role(db, other)
    url = psycopg.conninfo.make_conninfo(
        cfg.database_url.get_secret_value(), user="nifds_api", password=password
    )
    worker = psycopg.conninfo.make_conninfo(
        cfg.database_url.get_secret_value(), user="nifds_worker", password=other
    )
    return Settings(database_url=url), Settings(database_url=worker)
