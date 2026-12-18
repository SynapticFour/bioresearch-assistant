"""Move DRS objects from BRA v0.2.18's Ferrum (``drs`` image, SQLite) to the ``compute`` Ferrum.

BRA v0.2.18 ran Ferrum's ``drs`` image with its own SQLite database (volume
``ferrum_drs_data``). From v0.2.19 BRA runs Ferrum's ``compute`` profile on Postgres
(DRS and WES in one Ferrum). Objects stored in v0.2.18 stay in the old volume until
this script copies them. For each object it:

1. reads name, aliases, owner and SHA-256 from the old SQLite file (read-only),
2. downloads the bytes from the old Ferrum (``/api/v1/drs/objects/{id}/stream``;
   Ferrum decrypts what it stored with Crypt4GH),
3. uploads them to the new Ferrum and checks the SHA-256,
4. sets the old id and the old aliases as aliases, so ``drs_object_id`` references in
   BRA keep resolving, and sets owner and team as before,
5. appends ``{"old_id", "ferrum_id", "sha256", "size"}`` to the map file.

The default is a dry run. Re-runs skip ids already in the map file. Bundles are listed
and skipped (none are created by BRA).

Both Ferrums take the short-lived ``ferrum:admin`` token this script signs with
``FERRUM_DRS_ADMIN_SECRET`` (their ``FERRUM_AUTH__JWT_SECRET``).

Usage (docker-compose.yml, profile ``migrate`` starts the old Ferrum read-only):

  docker compose --profile migrate up -d ferrum-drs-legacy
  docker compose --profile migrate run --rm drs-migrate                 # dry run
  docker compose --profile migrate run --rm drs-migrate --apply
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from import_drs_to_ferrum import _ALIAS_CHARS, admin_token  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.services.ferrum_backend import drs_origin  # noqa: E402


@dataclass
class OldObject:
    id: str
    name: str | None
    size: int
    sha256: str | None
    owner_sub: str | None
    owner_team: str | None
    is_bundle: bool
    aliases: list[str] = field(default_factory=list)


def _columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def old_objects(db_path: Path) -> Iterator[OldObject]:
    """Objects in the v0.2.18 Ferrum SQLite database, opened read-only."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    try:
        cols = _columns(con, "drs_objects")
        owner_cols = "owner_sub, owner_team" if "owner_sub" in cols else "NULL, NULL"
        rows = con.execute(
            f"SELECT id, name, size, COALESCE(is_bundle, 0), aliases, {owner_cols} "
            "FROM drs_objects ORDER BY id"
        ).fetchall()
        sums = dict(
            con.execute(
                "SELECT object_id, checksum FROM drs_checksums "
                "WHERE lower(type) IN ('sha-256', 'sha256')"
            ).fetchall()
        )
    finally:
        con.close()
    for oid, name, size, is_bundle, aliases, owner_sub, owner_team in rows:
        try:
            alias_list = [a for a in json.loads(aliases or "[]") if isinstance(a, str)]
        except ValueError:
            alias_list = []
        yield OldObject(
            id=oid,
            name=name,
            size=int(size or 0),
            sha256=sums.get(oid),
            owner_sub=owner_sub,
            owner_team=owner_team,
            is_bundle=bool(is_bundle),
            aliases=alias_list,
        )


def already_migrated(map_path: Path) -> set[str]:
    if not map_path.is_file():
        return set()
    return {
        json.loads(line)["old_id"]
        for line in map_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    }


def migrate_one(
    old: httpx.Client, new: httpx.Client, old_origin: str, new_origin: str, obj: OldObject
) -> dict:
    name = obj.name or obj.id
    with tempfile.NamedTemporaryFile(prefix="drs-migrate-") as tmp:
        digest = hashlib.sha256()
        with old.stream("GET", f"{old_origin}/api/v1/drs/objects/{obj.id}/stream") as resp:
            resp.raise_for_status()
            for chunk in resp.iter_bytes(1 << 20):
                tmp.write(chunk)
                digest.update(chunk)
        tmp.flush()
        sha = digest.hexdigest()
        if obj.sha256 and obj.sha256 != sha:
            raise RuntimeError(
                f"{obj.id}: old Ferrum served bytes with sha256 {sha}, not {obj.sha256}"
            )
        tmp.seek(0)
        up = new.post(
            f"{new_origin}/api/v1/drs/ingest/file",
            data={"name": name},
            files={"file": (name, tmp, "application/octet-stream")},
        )
    up.raise_for_status()
    created = up.json()
    ferrum_id = created["id"]
    new_sha = next(
        (
            c.get("checksum")
            for c in created.get("checksums") or []
            if str(c.get("type", "")).lower() in ("sha-256", "sha256")
        ),
        None,
    )
    if new_sha and new_sha != sha:
        raise RuntimeError(f"{obj.id}: new Ferrum checksum {new_sha} != {sha}")
    aliases = [a for a in [obj.id, *obj.aliases] if set(a) <= _ALIAS_CHARS and 0 < len(a) <= 255]
    if aliases:
        new.put(
            f"{new_origin}/api/v1/drs/objects/{ferrum_id}", json={"aliases": aliases}
        ).raise_for_status()
    if obj.owner_sub or obj.owner_team:
        new.put(
            f"{new_origin}/api/v1/drs/objects/{ferrum_id}/owner",
            json={"owner_sub": obj.owner_sub, "owner_team": obj.owner_team},
        ).raise_for_status()
    return {"old_id": obj.id, "ferrum_id": ferrum_id, "sha256": sha, "size": obj.size}


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--apply", action="store_true", help="migrate (default: dry run)")
    p.add_argument("--map", type=Path, default=Path("drs-migrate-map.jsonl"), help="map file")
    p.add_argument("--legacy-db", type=Path, default=Path("/legacy/ferrum.db"))
    p.add_argument("--legacy", default="http://ferrum-drs-legacy:8080", help="old Ferrum URL")
    p.add_argument("--ferrum", default=settings.ferrum_drs_url, help="new Ferrum DRS URL")
    p.add_argument("--issuer", default=(settings.oidc_issuer or "").strip() or None)
    p.add_argument(
        "--audience",
        default=(settings.passport_audience or settings.oidc_client_id or "").strip() or None,
    )
    args = p.parse_args(argv)

    if not args.legacy_db.is_file():
        print(f"no v0.2.18 Ferrum database at {args.legacy_db}", file=sys.stderr)
        return 2
    done = already_migrated(args.map)
    objects = [o for o in old_objects(args.legacy_db) if o.id not in done]
    bundles = [o for o in objects if o.is_bundle]
    todo = [o for o in objects if not o.is_bundle]
    total = sum(o.size for o in todo)
    print(f"{len(todo)} objects ({total / 1048576:.1f} MiB) to migrate, {len(done)} done before")
    for o in todo:
        print(
            f"  {o.id}  {o.name or '-'}  {o.size} B  "
            f"owner={o.owner_sub or '-'} team={o.owner_team or '-'}"
        )
    for o in bundles:
        print(f"  skip bundle {o.id}")
    if not args.apply:
        print("dry run: nothing migrated (use --apply)")
        return 0
    if not args.ferrum:
        print("FERRUM_DRS_URL is not set", file=sys.stderr)
        return 2
    secret = os.environ.get("FERRUM_DRS_ADMIN_SECRET", "").strip()
    if len(secret) < 32:
        print("FERRUM_DRS_ADMIN_SECRET must be set (32+ characters)", file=sys.stderr)
        return 2
    headers = {"Authorization": f"Bearer {admin_token(secret, args.issuer, args.audience)}"}
    timeout = httpx.Timeout(60.0, read=600.0, write=None)
    old_origin, new_origin = drs_origin(args.legacy), drs_origin(args.ferrum)
    failed = 0
    with (
        httpx.Client(headers=headers, timeout=timeout) as old,
        httpx.Client(headers=headers, timeout=timeout) as new,
        args.map.open("a") as out,
    ):
        for o in todo:
            try:
                row = migrate_one(old, new, old_origin, new_origin, o)
            except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as exc:
                failed += 1
                print(f"FAIL {o.id}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(row) + "\n")
            out.flush()
            print(f"ok   {o.id} -> {row['ferrum_id']}")
    print(f"migrated {len(todo) - failed}, failed {failed}; map: {args.map}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
