"""BRA DRS in Ferrum's layout (Ferrum ADR-042): /api/v1/drs, deprecated old paths, streaming."""

from __future__ import annotations

import hashlib
import tracemalloc
from io import BytesIO

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_ingest_file_list_and_stream_under_api_v1(async_client: AsyncClient) -> None:
    payload = b"bra drs api v1 " * 1000
    r = await async_client.post(
        "/api/v1/drs/ingest/file",
        data={"name": "api-v1.bin"},
        files={"file": ("api-v1.bin", BytesIO(payload), "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    obj = r.json()
    assert obj["size"] == len(payload)
    # SHA-256 first, as Ferrum lists it.
    assert obj["checksums"][0] == {
        "type": "sha-256",
        "checksum": hashlib.sha256(payload).hexdigest(),
    }
    # The access URL is the Ferrum-layout stream path.
    url = obj["access_methods"][0]["access_url"]["url"]
    assert url.endswith(f"/api/v1/drs/objects/{obj['id']}/stream")

    listing = await async_client.get("/api/v1/drs/objects")
    assert listing.status_code == 200
    assert isinstance(listing.json(), list)
    assert any(o["id"] == obj["id"] for o in listing.json())

    stream = await async_client.get(f"/api/v1/drs/objects/{obj['id']}/stream")
    assert stream.status_code == 200
    assert stream.content == payload
    assert "deprecation" not in stream.headers


@pytest.mark.asyncio
async def test_old_paths_answer_with_deprecation_headers(async_client: AsyncClient) -> None:
    r = await async_client.post(
        "/ga4gh/drs/v1/objects",
        data={"name": "old-path.txt"},
        files={"file": ("old-path.txt", BytesIO(b"old"), "text/plain")},
    )
    assert r.status_code == 201, r.text
    assert r.headers["link"] == '</api/v1/drs/ingest/file>; rel="successor-version"'
    assert r.headers["sunset"] == "Fri, 15 Jan 2027 00:00:00 GMT"
    obj_id = r.json()["id"]

    old_list = await async_client.get("/ga4gh/drs/v1/objects")
    assert old_list.status_code == 200
    assert "objects" in old_list.json()  # old shape kept for this release
    assert old_list.headers["link"] == '</api/v1/drs/objects>; rel="successor-version"'

    old_stream = await async_client.get(f"/ga4gh/drs/v1/objects/{obj_id}/stream")
    assert old_stream.status_code == 200
    assert old_stream.headers["deprecation"].startswith("@")

    # Spec paths carry no deprecation.
    spec = await async_client.get(f"/ga4gh/drs/v1/objects/{obj_id}")
    assert spec.status_code == 200
    assert "deprecation" not in spec.headers


@pytest.mark.asyncio
async def test_upload_is_streamed_not_held_in_memory(async_client: AsyncClient) -> None:
    size = 32 * 1024 * 1024
    body = BytesIO(b"\0" * size)
    tracemalloc.start()
    try:
        r = await async_client.post(
            "/api/v1/drs/ingest/file",
            data={"name": "big-stream.bin"},
            files={"file": ("big-stream.bin", body, "application/octet-stream")},
        )
        _, peak_before_body = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert r.status_code == 200, r.text
    assert r.json()["size"] == size
    # The file itself was built before tracing started. Streaming adds a few MiB of
    # buffers (about 0.07x here); reading the upload whole adds one full copy (about 1x).
    assert peak_before_body < 0.25 * size, f"peak {peak_before_body >> 20} MiB"


@pytest.mark.asyncio
async def test_extract_metadata_under_api_v1(async_client: AsyncClient) -> None:
    resp = await async_client.post(
        "/api/v1/drs/objects/extract-metadata",
        files={"file": ("x.fasta", BytesIO(b">seq1\nACGT\n"), "text/x-fasta")},
    )
    assert resp.status_code == 200
