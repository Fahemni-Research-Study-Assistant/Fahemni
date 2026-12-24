"""Release rehearsal must refuse unsafe input before touching a database."""
import pytest

from scripts import week6_release as release

HEAD = "a4190c190004"
LEGACY = "e3140a190002"


@pytest.mark.parametrize("source", [HEAD, LEGACY, "89d83822a3d7"])
def test_candidate_revision_preflight(source):
    assert len(release.migration_preflight(source, HEAD)) == 64


@pytest.mark.parametrize("source, head", [
    ("unknown", HEAD), (LEGACY, "unknown"), (LEGACY, "head"),
    ("a4190c", HEAD), ("bad:revision", HEAD),
])
def test_revision_guard(source, head):
    with pytest.raises(ValueError):
        release.migration_preflight(source, head)


@pytest.mark.parametrize("url", [
    "sqlite:///test.db", "postgresql://user@localhost/db",
    "postgresql+psycopg://user@localhost/db?sslmode=require",
    "postgresql+psycopg:///db",
])
def test_require_explicit_supported_database_url(url):
    with pytest.raises(ValueError):
        release.database_url(url)


def test_online_downgrade_and_live_migration_refused(monkeypatch):
    url = release.database_url("postgresql+psycopg://test@localhost/live")
    monkeypatch.setattr(release.subprocess, "run", lambda *_a, **_k: pytest.fail("DB command"))
    with pytest.raises(ValueError, match="isolated"):
        release.migrate(url, "live", "upgrade", HEAD)
    with pytest.raises(ValueError, match="Online downgrade"):
        release.migrate(url, "fahemni_w4_restore_test", "downgrade", LEGACY)
    scratch = url.set(database="fahemni_w4_restore_test")
    with pytest.raises(ValueError, match="source"):
        release.migrate(scratch, scratch.database, "upgrade", HEAD)


def test_projection_rejects_table_or_column_removal(monkeypatch):
    monkeypatch.setattr(release, "public_columns", lambda *_: {"papers": ["paper_id"]})
    with pytest.raises(ValueError, match="drops"):
        release.projection(None, "db", {"papers": ["paper_id", "filename"]})
    with pytest.raises(ValueError, match="drops"):
        release.projection(None, "db", {"notes": ["note_id"]})


def test_corrupt_backup_refused_before_database_access(tmp_path):
    archive = tmp_path / "backup-20261224T000000Z-000000000001"
    archive.mkdir()
    with pytest.raises(ValueError):
        release.rehearse(None, None, archive, tmp_path / "output", HEAD)
    assert not (tmp_path / "output").exists()


def test_wrong_cluster_or_major_refused(monkeypatch):
    class Tools:
        def sql(self, query, *, database):
            assert database == "postgres"
            return '{"cluster":"1","role":"test","version":"170001"}'

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def execute(self, _):
            return self

        def scalar_one(self):
            return self.identity

    conn = Connection()

    class Engine:
        def connect(self):
            return conn

        def dispose(self):
            pass

    monkeypatch.setattr(release, "create_engine", lambda *_a, **_k: Engine())
    url = release.database_url("postgresql+psycopg://test@localhost/db")
    conn.identity = {"cluster": "2", "role": "test", "version": "170001"}
    with pytest.raises(ValueError, match="different cluster"):
        release.verify_cluster(Tools(), url, {"server_version": "17.1"})
    conn.identity = {"cluster": "1", "role": "test", "version": "170001"}
    with pytest.raises(ValueError, match="same PostgreSQL major"):
        release.verify_cluster(Tools(), url, {"server_version": "16.2"})
    assert release.verify_cluster(Tools(), url, {"server_version": "17.1"}) == 17
