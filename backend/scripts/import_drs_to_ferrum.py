"""Import BRA's local DRS objects into Ferrum (Ferrum ADR-043 step 5).

BRA standalone now uses Ferrum's ``drs`` image as its DRS. Objects stored by
earlier releases live under ``DRS_STORAGE_PATH`` with their owners in
``.drs-acl.json``. For each file this script:

1. uploads it to Ferrum (``POST /api/v1/drs/ingest/file``, streamed),
2. checks that Ferrum's SHA-256 matches the file (and BRA's recorded one),
3. gives it its BRA id as alias, so ``drs_object_id`` references keep resolving,
4. sets its owner and team from the ACL (``PUT /api/v1/drs/objects/{id}/owner``),
5. appends ``{"bra_id", "ferrum_id", "sha256", "size"}`` to the map file.

The default is a dry run that only lists what would be imported. Re-runs skip
ids already in the map file, so an interrupted import can be resumed.
Files without an ACL owner are imported without owner (hidden in user/team
isolation) unless ``--default-user`` is given.

The script signs a short-lived ``ferrum:admin`` token with
``FERRUM_DRS_ADMIN_SECRET`` (the HS256 secret the ``ferrum-drs`` service gets as
``FERRUM_AUTH__JWT_SECRET``). Issuer and audience follow BRA's OIDC settings, as
Ferrum checks them.

Usage (in the backend container):

  python scripts/import_drs_to_ferrum.py                       # dry run
  python scripts/import_drs_to_ferrum.py --apply --map /app/data/drs-import-map.jsonl
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import httpx
import jwt

# Allow `python scripts/import_drs_to_ferrum.py` from backend/
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_settings  # noqa: E402
from app.services.ferrum_backend import drs_origin  # noqa: E402

ACL_NAME = ".drs-acl.json"
# Aliases Ferrum accepts (ferrum_core::validate_drs_name).
_ALIAS_CHARS = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._-/: ")


@dataclass
class LocalObject:
    bra_id: str
    path: Path
    size: int
    user_id: str | None
    team_id: str | None
    sha256: str | None


def local_objects(root: Path, skip: Path | None = None) -> Iterator[LocalObject]:
    """Files under DRS storage with their ACL entries (temporary files and ``skip`` left out)."""
    acl_path = root / ACL_NAME
    acl = json.loads(acl_path.read_text(encoding="utf-8")) if acl_path.is_file() else {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        if skip is not None and path.resolve() == skip:
            continue
        rel = path.relative_to(root).as_posix()
        if rel == ACL_NAME or path.name.startswith(".upload-") or rel.endswith(".json.tmp"):
            continue
        entry = acl.get(rel) or {}
        yield LocalObject(
            bra_id=rel,
            path=path,
            size=path.stat().st_size,
            user_id=entry.get("user_id"),
            team_id=entry.get("team_id"),
            sha256=entry.get("sha256"),
        )


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def admin_token(secret: str, issuer: str | None, audience: str | None) -> str:
    now = int(time.time())
    claims: dict[str, object] = {
        "sub": "bra-drs-import",
        "scope": "ferrum:admin",
        "iat": now,
        "exp": now + 900,
    }
    if issuer:
        claims["iss"] = issuer
    if audience:
        claims["aud"] = audience
    return jwt.encode(claims, secret, algorithm="HS256")


def already_imported(map_path: Path) -> set[str]:
    if not map_path.is_file():
        return set()
    done = set()
    for line in map_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            done.add(json.loads(line)["bra_id"])
    return done


def import_one(client: httpx.Client, origin: str, obj: LocalObject, owner: LocalObject) -> dict:
    with obj.path.open("rb") as fh:
        up = client.post(
            f"{origin}/api/v1/drs/ingest/file",
            data={"name": obj.path.name},
            files={"file": (obj.path.name, fh, "application/octet-stream")},
        )
    up.raise_for_status()
    created = up.json()
    ferrum_id = created["id"]
    ferrum_sha = next(
        (
            c.get("checksum")
            for c in created.get("checksums") or []
            if str(c.get("type", "")).lower() in ("sha-256", "sha256")
        ),
        None,
    )
    local_sha = sha256_of(obj.path)
    if obj.sha256 and obj.sha256 != local_sha:
        raise RuntimeError(f"{obj.bra_id}: file changed since BRA recorded it")
    if ferrum_sha and ferrum_sha != local_sha:
        raise RuntimeError(f"{obj.bra_id}: Ferrum checksum {ferrum_sha} != {local_sha}")
    if set(obj.bra_id) <= _ALIAS_CHARS and len(obj.bra_id) <= 255:
        client.put(
            f"{origin}/api/v1/drs/objects/{ferrum_id}", json={"aliases": [obj.bra_id]}
        ).raise_for_status()
    if owner.user_id or owner.team_id:
        client.put(
            f"{origin}/api/v1/drs/objects/{ferrum_id}/owner",
            json={"owner_sub": owner.user_id, "owner_team": owner.team_id},
        ).raise_for_status()
    return {"bra_id": obj.bra_id, "ferrum_id": ferrum_id, "sha256": local_sha, "size": obj.size}


def main(argv: list[str] | None = None) -> int:
    settings = get_settings()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--apply", action="store_true", help="import (default: dry run)")
    p.add_argument("--map", type=Path, default=Path("drs-import-map.jsonl"), help="map file")
    p.add_argument("--storage", type=Path, default=Path(settings.drs_storage_path))
    p.add_argument("--ferrum", default=settings.ferrum_drs_url, help="Ferrum DRS URL")
    p.add_argument("--issuer", default=(settings.oidc_issuer or "").strip() or None)
    p.add_argument(
        "--audience",
        default=(settings.passport_audience or settings.oidc_client_id or "").strip() or None,
    )
    p.add_argument("--default-user", help="owner for files without an ACL entry")
    p.add_argument("--default-team", help="team for files without an ACL entry")
    args = p.parse_args(argv)

    root = args.storage.resolve()
    if not root.is_dir():
        print(f"no DRS storage at {root}", file=sys.stderr)
        return 2
    done = already_imported(args.map)
    map_path = args.map.resolve()
    todo = [o for o in local_objects(root, skip=map_path) if o.bra_id not in done]
    total = sum(o.size for o in todo)
    print(f"{len(todo)} objects ({total / 1048576:.1f} MiB) to import, {len(done)} done before")
    for o in todo:
        owner = o.user_id or args.default_user or "-"
        print(
            f"  {o.bra_id}  {o.size} B  owner={owner} team={o.team_id or args.default_team or '-'}"
        )
    if not args.apply:
        print("dry run: nothing imported (use --apply)")
        return 0

    if not args.ferrum:
        print("FERRUM_DRS_URL is not set", file=sys.stderr)
        return 2
    secret = os.environ.get("FERRUM_DRS_ADMIN_SECRET", "").strip()
    if len(secret) < 32:
        print("FERRUM_DRS_ADMIN_SECRET must be set (32+ characters)", file=sys.stderr)
        return 2
    origin = drs_origin(args.ferrum)
    headers = {"Authorization": f"Bearer {admin_token(secret, args.issuer, args.audience)}"}
    failed = 0
    timeout = httpx.Timeout(60.0, read=600.0, write=None)
    with httpx.Client(headers=headers, timeout=timeout) as client, args.map.open("a") as out:
        for o in todo:
            owner = LocalObject(
                o.bra_id,
                o.path,
                o.size,
                o.user_id or args.default_user,
                o.team_id or (args.default_team if not o.user_id else None),
                o.sha256,
            )
            try:
                row = import_one(client, origin, o, owner)
            except (httpx.HTTPError, RuntimeError, KeyError, ValueError) as exc:
                failed += 1
                print(f"FAIL {o.bra_id}: {exc}", file=sys.stderr)
                continue
            out.write(json.dumps(row) + "\n")
            out.flush()
            print(f"ok   {o.bra_id} -> {row['ferrum_id']}")
    print(f"imported {len(todo) - failed}, failed {failed}; map: {args.map}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
