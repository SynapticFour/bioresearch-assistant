"""scripts/import_drs_to_ferrum.py against a simulated Ferrum."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import httpx
import jwt
import pytest

_SPEC = importlib.util.spec_from_file_location(
    "import_drs_to_ferrum",
    Path(__file__).resolve().parents[1] / "scripts" / "import_drs_to_ferrum.py",
)
assert _SPEC and _SPEC.loader
importer = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = importer  # dataclasses look the module up
_SPEC.loader.exec_module(importer)

SECRET = "s" * 40


@pytest.fixture
def storage(tmp_path: Path) -> Path:
    root = tmp_path / "drs"
    root.mkdir()
    (root / "alice.vcf").write_bytes(b"##fileformat=VCFv4.2\n")
    (root / "runs").mkdir()
    (root / "runs" / "out.bam").write_bytes(b"BAM\x01")
    (root / ".upload-123.tmp").write_bytes(b"partial")
    acl = {
        "alice.vcf": {
            "user_id": "alice",
            "team_id": "group:lab-a",
            "sha256": hashlib.sha256(b"##fileformat=VCFv4.2\n").hexdigest(),
        }
    }
    (root / ".drs-acl.json").write_text(json.dumps(acl))
    return root


class FakeFerrum:
    def __init__(self, bad_checksum: bool = False) -> None:
        self.calls: list[tuple[str, str, dict | None]] = []
        self.tokens: list[str] = []
        self.bad_checksum = bad_checksum
        self.n = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.tokens.append(request.headers.get("Authorization", ""))
        body = request.read()
        if request.url.path == "/api/v1/drs/ingest/file":
            self.n += 1
            content = body.split(b"\r\n\r\n")[-1].rsplit(b"\r\n--", 1)[0]
            digest = "0" * 64 if self.bad_checksum else hashlib.sha256(content).hexdigest()
            self.calls.append(("POST", request.url.path, None))
            return httpx.Response(
                200,
                json={
                    "id": f"F{self.n}",
                    "size": len(content),
                    "checksums": [{"type": "sha-256", "checksum": digest}],
                },
            )
        self.calls.append((request.method, request.url.path, json.loads(body)))
        return httpx.Response(200, json={})


def run(monkeypatch: pytest.MonkeyPatch, fake: FakeFerrum, argv: list[str]) -> int:
    real = httpx.Client

    def client(*args: object, **kwargs: object) -> httpx.Client:
        kwargs["transport"] = httpx.MockTransport(fake)
        return real(*args, **kwargs)

    monkeypatch.setattr(importer.httpx, "Client", client)
    monkeypatch.setenv("FERRUM_DRS_ADMIN_SECRET", SECRET)
    return importer.main(argv)


def test_dry_run_imports_nothing(monkeypatch, storage, tmp_path, capsys) -> None:
    fake = FakeFerrum()
    code = run(monkeypatch, fake, ["--storage", str(storage), "--map", str(tmp_path / "m")])
    assert code == 0
    assert fake.calls == []
    out = capsys.readouterr().out
    assert "2 objects" in out and "dry run" in out
    assert ".upload-" not in out


def test_apply_uploads_sets_alias_and_owner(monkeypatch, storage, tmp_path) -> None:
    fake = FakeFerrum()
    map_path = tmp_path / "map.jsonl"
    argv = [
        "--apply",
        "--storage",
        str(storage),
        "--map",
        str(map_path),
        "--ferrum",
        "http://ferrum.test/ga4gh/drs/v1",
        "--issuer",
        "https://idp.example",
        "--audience",
        "bra",
    ]
    assert run(monkeypatch, fake, argv) == 0
    assert fake.calls == [
        ("POST", "/api/v1/drs/ingest/file", None),
        ("PUT", "/api/v1/drs/objects/F1", {"aliases": ["alice.vcf"]}),
        (
            "PUT",
            "/api/v1/drs/objects/F1/owner",
            {"owner_sub": "alice", "owner_team": "group:lab-a"},
        ),
        ("POST", "/api/v1/drs/ingest/file", None),
        ("PUT", "/api/v1/drs/objects/F2", {"aliases": ["runs/out.bam"]}),
    ]
    rows = [json.loads(line) for line in map_path.read_text().splitlines()]
    assert [(r["bra_id"], r["ferrum_id"]) for r in rows] == [
        ("alice.vcf", "F1"),
        ("runs/out.bam", "F2"),
    ]
    claims = jwt.decode(
        fake.tokens[0].removeprefix("Bearer "), SECRET, algorithms=["HS256"], audience="bra"
    )
    assert claims["scope"] == "ferrum:admin"
    assert claims["iss"] == "https://idp.example"
    assert claims["exp"] - claims["iat"] <= 900

    # A second run finds everything in the map and imports nothing.
    fake2 = FakeFerrum()
    assert run(monkeypatch, fake2, argv) == 0
    assert fake2.calls == []


def test_checksum_mismatch_fails_that_object(monkeypatch, storage, tmp_path) -> None:
    fake = FakeFerrum(bad_checksum=True)
    map_path = tmp_path / "map.jsonl"
    argv = ["--apply", "--storage", str(storage), "--map", str(map_path)]
    argv += ["--ferrum", "http://ferrum.test/ga4gh/drs/v1"]
    assert run(monkeypatch, fake, argv) == 1
    assert not map_path.exists() or map_path.read_text() == ""


def test_apply_needs_a_real_secret(monkeypatch, storage, tmp_path) -> None:
    monkeypatch.setenv("FERRUM_DRS_ADMIN_SECRET", "")
    argv = ["--apply", "--storage", str(storage), "--map", str(tmp_path / "m")]
    argv += ["--ferrum", "http://ferrum.test/ga4gh/drs/v1"]
    assert importer.main(argv) == 2


def test_map_file_inside_storage_is_not_imported(monkeypatch, storage) -> None:
    fake = FakeFerrum()
    map_path = storage / "drs-import-map.jsonl"
    argv = ["--apply", "--storage", str(storage), "--map", str(map_path)]
    argv += ["--ferrum", "http://ferrum.test/ga4gh/drs/v1"]
    assert run(monkeypatch, fake, argv) == 0
    fake2 = FakeFerrum()
    assert run(monkeypatch, fake2, argv) == 0
    assert fake2.calls == []
