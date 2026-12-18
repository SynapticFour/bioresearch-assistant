"""scripts/migrate_ferrum_drs.py: v0.2.18 Ferrum (SQLite) -> compute Ferrum, simulated."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import httpx
import pytest

_SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(_SCRIPTS))
_SPEC = importlib.util.spec_from_file_location(
    "migrate_ferrum_drs", _SCRIPTS / "migrate_ferrum_drs.py"
)
assert _SPEC and _SPEC.loader
migrator = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = migrator
_SPEC.loader.exec_module(migrator)

SECRET = "s" * 40
BYTES = {"01OLDA": b"alpha bytes\n" * 100, "01OLDB": b"beta\n"}


def _legacy_db(path: Path) -> None:
    con = sqlite3.connect(path)
    con.executescript(
        """
        CREATE TABLE drs_objects (id TEXT PRIMARY KEY, name TEXT, size INTEGER,
          is_bundle INTEGER, aliases TEXT, owner_sub TEXT, owner_team TEXT);
        CREATE TABLE drs_checksums (object_id TEXT, type TEXT, checksum TEXT);
        """
    )
    con.execute(
        "INSERT INTO drs_objects VALUES "
        "('01OLDA', 'a.vcf', ?, 0, '[\"study/a.vcf\"]', 'alice', NULL)",
        (len(BYTES["01OLDA"]),),
    )
    con.execute(
        "INSERT INTO drs_objects VALUES ('01OLDB', 'b.txt', ?, 0, '[]', NULL, 'org:lab')",
        (len(BYTES["01OLDB"]),),
    )
    con.execute("INSERT INTO drs_objects VALUES ('01BUNDLE', 'b', 0, 1, '[]', NULL, NULL)")
    for oid, data in BYTES.items():
        con.execute(
            "INSERT INTO drs_checksums VALUES (?, 'sha-256', ?)",
            (oid, hashlib.sha256(data).hexdigest()),
        )
    con.commit()
    con.close()


class Ferrums:
    def __init__(self, corrupt: bool = False) -> None:
        self.corrupt = corrupt
        self.calls: list[tuple[str, str, bytes]] = []
        self.next_id = 0

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = request.read()
        self.calls.append((request.method, str(request.url), body))
        assert request.headers["authorization"].startswith("Bearer ")
        host, path = request.url.host, request.url.path
        if host == "legacy" and path.endswith("/stream"):
            oid = path.split("/")[-2]
            data = BYTES[oid] + (b"x" if self.corrupt else b"")
            return httpx.Response(200, content=data)
        if host == "ferrum" and path == "/api/v1/drs/ingest/file":
            self.next_id += 1
            data = body.split(b"\r\n\r\n", 2)[-1].rsplit(b"\r\n--", 1)[0]
            return httpx.Response(
                201,
                json={
                    "id": f"01NEW{self.next_id}",
                    "checksums": [
                        {"type": "sha-256", "checksum": hashlib.sha256(data).hexdigest()}
                    ],
                },
            )
        if host == "ferrum" and request.method == "PUT":
            return httpx.Response(200, json={})
        return httpx.Response(404)


@pytest.fixture
def ferrums(monkeypatch):
    fake = Ferrums()
    real = httpx.Client

    def client(*args: object, **kwargs: object) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(fake.handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(migrator.httpx, "Client", client)
    monkeypatch.setenv("FERRUM_DRS_ADMIN_SECRET", SECRET)
    return fake


def _args(tmp_path: Path, *extra: str) -> list[str]:
    return [
        "--legacy-db",
        str(tmp_path / "ferrum.db"),
        "--legacy",
        "http://legacy:8080",
        "--ferrum",
        "http://ferrum:8080/ga4gh/drs/v1",
        "--map",
        str(tmp_path / "map.jsonl"),
        *extra,
    ]


def test_dry_run_lists_and_changes_nothing(tmp_path, ferrums, capsys) -> None:
    _legacy_db(tmp_path / "ferrum.db")
    assert migrator.main(_args(tmp_path)) == 0
    out = capsys.readouterr().out
    assert "2 objects" in out and "skip bundle 01BUNDLE" in out
    assert ferrums.calls == []


def test_apply_copies_bytes_aliases_and_owner(tmp_path, ferrums) -> None:
    _legacy_db(tmp_path / "ferrum.db")
    assert migrator.main(_args(tmp_path, "--apply")) == 0
    rows = [json.loads(line) for line in (tmp_path / "map.jsonl").read_text().splitlines()]
    assert [r["old_id"] for r in rows] == ["01OLDA", "01OLDB"]
    puts = [(url, json.loads(body)) for m, url, body in ferrums.calls if m == "PUT"]
    assert (
        "http://ferrum:8080/api/v1/drs/objects/01NEW1",
        {"aliases": ["01OLDA", "study/a.vcf"]},
    ) in puts
    assert (
        "http://ferrum:8080/api/v1/drs/objects/01NEW1/owner",
        {"owner_sub": "alice", "owner_team": None},
    ) in puts
    assert (
        "http://ferrum:8080/api/v1/drs/objects/01NEW2/owner",
        {"owner_sub": None, "owner_team": "org:lab"},
    ) in puts
    # Re-run: nothing left.
    calls = len(ferrums.calls)
    assert migrator.main(_args(tmp_path, "--apply")) == 0
    assert len(ferrums.calls) == calls


def test_checksum_mismatch_fails_and_is_not_mapped(tmp_path, ferrums) -> None:
    ferrums.corrupt = True
    _legacy_db(tmp_path / "ferrum.db")
    assert migrator.main(_args(tmp_path, "--apply")) == 1
    assert not (tmp_path / "map.jsonl").read_text().strip()
    assert not any(m == "POST" for m, _, _ in ferrums.calls)


def test_apply_needs_admin_secret(tmp_path, ferrums, monkeypatch) -> None:
    monkeypatch.setenv("FERRUM_DRS_ADMIN_SECRET", "short")
    _legacy_db(tmp_path / "ferrum.db")
    assert migrator.main(_args(tmp_path, "--apply")) == 2
