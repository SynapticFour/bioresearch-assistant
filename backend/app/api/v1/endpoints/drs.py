"""GA4GH Data Repository Service (DRS) v1.3 API endpoints.

Reference: https://ga4gh.github.io/data-repository-service-schemas/

Same layout as Ferrum (Ferrum ADR-042), so clients see one DRS API whether BRA runs
alone or in front of Ferrum:

- ``router`` (``/ga4gh/drs/v1``): only what the DRS specification defines.
- ``ext_router`` (``/api/v1/drs``): catalog, upload, byte stream, metadata extraction.
  Upload and list match Ferrum's ``/api/v1/drs/ingest/file`` and ``/api/v1/drs/objects``.
- ``legacy_router`` (``/ga4gh/drs/v1``): the old places of those endpoints, kept for one
  release as deprecated aliases (``Deprecation``/``Sunset``/``Link`` headers, see
  ``app.services.ferrum_backend.deprecation_headers``).
"""

import logging
import re
from collections.abc import AsyncIterator
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from starlette.responses import Response, StreamingResponse

from app.core.auth import get_current_user
from app.core.config import get_settings
from app.schemas.drs import (
    AccessURL,
    DrsObject,
    DrsObjectListResponse,
    DrsObjectSummary,
    DrsServiceInfo,
)
from app.services.drs_service import (
    ObjectOwnedByOther,
    UploadTooLarge,
    _safe_object_id,
    get_access_url,
    get_object,
    get_service_info,
    object_allowed_for_user,
    register_object_stream,
)
from app.services.drs_service import (
    list_objects as service_list_objects,
)
from app.services.drs_service import (
    register_object_from_path as service_register_from_path,
)
from app.services.drs_streaming import iter_object_bytes
from app.services.ferrum_backend import ferrum_drs_configured, ingest_file_to_ferrum
from app.services.metadata_service import MetadataService

logger = logging.getLogger(__name__)

router = APIRouter(tags=["DRS"])
ext_router = APIRouter(tags=["DRS (BRA API)"])
legacy_router = APIRouter(tags=["DRS (deprecated paths)"])


@router.get("/service-info", response_model=DrsServiceInfo, status_code=status.HTTP_200_OK)
async def drs_service_info() -> DrsServiceInfo:
    """Return DRS service metadata (type.artifact=drs, optional object count/size)."""
    return get_service_info(object_count=None, total_size=None)


@legacy_router.get(
    "/objects",
    response_model=DrsObjectListResponse,
    status_code=status.HTTP_200_OK,
)
async def list_drs_objects(
    current_user: dict = Depends(get_current_user),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
) -> DrsObjectListResponse:
    """List DRS objects visible to the caller."""
    raw = service_list_objects(current_user=current_user, skip=skip, limit=limit)
    objects = [DrsObjectSummary(**x) for x in raw]
    return DrsObjectListResponse(objects=objects)


MAX_DRS_UPLOAD_SIZE = 500 * 1024 * 1024  # 500 MB
MAX_EXTRACT_METADATA_SIZE = 50 * 1024 * 1024  # 50 MB
RANGE_HEADER_RE = re.compile(r"bytes=(\d+)-(\d*)", re.IGNORECASE)


def _client_ip_for_audit(request: Request) -> str | None:
    """Best-effort client IP (proxy headers first), for structured DRS access logs."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip() or None
    xri = request.headers.get("x-real-ip")
    if xri:
        return xri.strip() or None
    if request.client:
        return request.client.host
    return None


def _log_drs_event(
    event: str,
    *,
    object_id: str,
    request: Request,
    detail: str | None = None,
) -> None:
    """Structured INFO log for DRS byte/metadata access (audit-friendly, no file contents)."""
    logger.info(
        "drs.%s object_id=%s client_ip=%s%s",
        event,
        object_id,
        _client_ip_for_audit(request) or "-",
        f" {detail}" if detail else "",
        extra={
            "drs_event": event,
            "object_id": object_id,
            "client_ip": _client_ip_for_audit(request),
            "detail": detail,
        },
    )


async def _upload_chunks(file: UploadFile, size: int = 1 << 20) -> AsyncIterator[bytes]:
    while chunk := await file.read(size):
        yield chunk


async def _read_capped(file: UploadFile, cap: int) -> bytes | None:
    """Read an upload in pieces; None as soon as it passes ``cap`` (rest not read)."""
    parts: list[bytes] = []
    total = 0
    async for chunk in _upload_chunks(file):
        total += len(chunk)
        if total > cap:
            return None
        parts.append(chunk)
    return b"".join(parts)


def _id_taken() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Objekt-ID ist bereits vergeben. Bitte einen anderen Namen wählen.",
    )


async def _store_upload(name: str, file: UploadFile, current_user: dict) -> str:
    """Stream an upload into DRS storage (memory use independent of file size)."""
    try:
        return await register_object_stream(
            name,
            _upload_chunks(file),
            max_bytes=MAX_DRS_UPLOAD_SIZE,
            current_user=current_user,
        )
    except ObjectOwnedByOther as e:
        raise _id_taken() from e
    except UploadTooLarge as e:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"Datei zu groß. Maximum: {MAX_DRS_UPLOAD_SIZE // 1024 // 1024}MB. "
                "Für größere Dateien Server-Pfad angeben."
            ),
        ) from e
    except ValueError as e:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(e)) from e


@legacy_router.post(
    "/objects",
    response_model=DrsObject,
    response_model_exclude_none=True,
    status_code=status.HTTP_201_CREATED,
    summary="DRS-Objekt registrieren",
    description="Upload (bis 500MB) oder Server-Pfad für große Dateien.",
)
async def register_drs_object(
    name: str = Form(..., min_length=1),
    file: UploadFile | None = File(default=None),
    path: str | None = Form(default=None),
    server_path: str | None = Form(default=None),
    description: str | None = Form(default=None),
    current_user: dict = Depends(get_current_user),
) -> DrsObject:
    """Register a DRS object: upload (max 500MB) or register existing path.

    Either `file` (direct upload) or `path` (relative under DRS storage) or
    `server_path` (absolute path on server; must be under drs_storage_path).
    """
    settings = get_settings()
    base_root = Path(settings.drs_storage_path).resolve()

    if file is not None and file.filename:
        filename = (name or file.filename or "upload").strip()
        if filename in (".", ".."):
            filename = "upload"
        object_id = await _store_upload(filename, file, current_user)
    elif server_path and server_path.strip():
        resolved = Path(server_path.strip()).resolve()
        if not resolved.exists():
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Datei nicht gefunden: {server_path}",
            )
        try:
            rel = resolved.relative_to(base_root)
        except ValueError as err:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Pfad nicht erlaubt (muss unter DRS-Speicher liegen)",
            ) from err
        object_id = str(rel).replace("\\", "/")
        if ".." in object_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Pfad nicht erlaubt",
            )
        if not resolved.is_file():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Server-Pfad muss eine Datei sein",
            )
        try:
            object_id = service_register_from_path(object_id, current_user=current_user)
        except ObjectOwnedByOther as e:
            raise _id_taken() from e
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e),
            ) from e
    elif path:
        try:
            object_id = service_register_from_path(path.strip(), current_user=current_user)
        except ObjectOwnedByOther as e:
            raise _id_taken() from e
        except ValueError as e:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(e),
            ) from e
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Entweder file, path oder server_path angeben",
        )
    obj = get_object(object_id, current_user=current_user)
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Object registered but metadata could not be read",
        )
    return obj


@legacy_router.post(
    "/objects/extract-metadata",
    status_code=status.HTTP_200_OK,
    summary="Datei-Metadaten extrahieren",
    description="Extrahiert Metadaten aus FASTA- oder VCF-Dateiinhalt (Header-Parsing).",
)
async def extract_file_metadata(
    file: UploadFile = File(...),
    current_user: dict = Depends(get_current_user),
) -> dict:
    """Extract metadata from file content (FASTA, VCF). Max 50 MB.

    Registered before ``/objects/{object_id:path}`` so ``extract-metadata`` is not
    interpreted as an object id (GA4GH clients may use path-style object ids).
    """
    content = await _read_capped(file, MAX_EXTRACT_METADATA_SIZE)
    if content is None:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Datei zu groß (max. 50 MB für Metadaten-Extraktion)",
        )
    try:
        content_str = content.decode("utf-8", errors="ignore")
    except Exception:
        content_str = ""
    service = MetadataService()
    filename = file.filename or ""
    if filename.endswith((".fasta", ".fa", ".fna")):
        metadata = await service.extract_from_fasta(content_str)
    elif filename.endswith(".vcf"):
        metadata = await service.extract_from_vcf_header(content_str)
    else:
        metadata = {
            "name": filename,
            "size": len(content),
            "format": "unknown",
        }
    return metadata


@router.get(
    "/objects/{object_id:path}/access/{access_id}",
    response_model=AccessURL,
    response_model_exclude_none=True,
    status_code=status.HTTP_200_OK,
)
async def get_drs_access(
    request: Request,
    object_id: str,
    access_id: str,
    current_user: dict = Depends(get_current_user),
) -> AccessURL:
    """Return a URL (and optional headers) that can be used to fetch the object bytes."""
    access = get_access_url(object_id, access_id, current_user=current_user)
    if access is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The requested DRS object or access method was not found.",
        )
    _log_drs_event(
        "get_access",
        object_id=object_id,
        request=request,
        detail=f"access_id={access_id}",
    )
    return access


@legacy_router.get(
    "/objects/{object_id:path}/stream",
    status_code=status.HTTP_200_OK,
    response_model=None,
)
async def stream_drs_object(
    request: Request,
    object_id: str,
    current_user: dict = Depends(get_current_user),
) -> StreamingResponse:
    """Stream object bytes (used by the URL returned in access_methods.access_url).

    Reads in fixed-size chunks with per-read timeouts (backpressure-friendly, Ferrum-style).
    Supports ``Range: bytes=START-END`` for conformance (HTTP 206 + ``Content-Range``).
    """
    path = _safe_object_id(object_id)
    if path is None or not path.is_file() or not object_allowed_for_user(object_id, current_user):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The requested DRS object was not found.",
        )
    file_size = path.stat().st_size
    range_header = request.headers.get("range")
    if range_header:
        match = RANGE_HEADER_RE.match(range_header.strip())
        if not match:
            raise HTTPException(
                status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
                detail="Invalid Range header",
            )
        start = int(match.group(1))
        end_part = match.group(2)
        end = int(end_part) if end_part else file_size - 1
        end = min(max(end, 0), file_size - 1)
        if start < 0 or start >= file_size or start > end:
            raise HTTPException(
                status_code=status.HTTP_416_REQUESTED_RANGE_NOT_SATISFIABLE,
                detail="Range not satisfiable",
            )
        content_range = f"bytes {start}-{end}/{file_size}"
        _log_drs_event(
            "stream_range",
            object_id=object_id,
            request=request,
            detail=content_range,
        )

        async def ranged_body() -> AsyncIterator[bytes]:
            async for chunk in iter_object_bytes(path, start=start, end_inclusive=end):
                yield chunk

        return StreamingResponse(
            ranged_body(),
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            media_type="application/octet-stream",
            headers={
                "Content-Range": content_range,
                "Accept-Ranges": "bytes",
            },
        )

    _log_drs_event("stream_full", object_id=object_id, request=request, detail=f"bytes={file_size}")

    async def full_body() -> AsyncIterator[bytes]:
        async for chunk in iter_object_bytes(path):
            yield chunk

    return StreamingResponse(
        full_body(),
        media_type="application/octet-stream",
        headers={
            "Accept-Ranges": "bytes",
            "Content-Disposition": f'attachment; filename="{path.name}"',
        },
    )


# GA4GH DRS: optional fields are omitted, not null (the schema has no nullable arrays).
@router.get(
    "/objects/{object_id:path}",
    response_model=DrsObject,
    response_model_exclude_none=True,
    status_code=status.HTTP_200_OK,
)
async def get_drs_object(
    request: Request,
    object_id: str,
    current_user: dict = Depends(get_current_user),
) -> DrsObject:
    """Get metadata for a DRS object by id.

    Registered after ``/access/`` and ``/stream`` so literal path segments like
    ``stream`` are not absorbed by ``{object_id:path}`` (GA4GH Range downloads).
    """
    obj = get_object(object_id, current_user=current_user)
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="The requested DRS object was not found.",
        )
    _log_drs_event("get_object", object_id=object_id, request=request)
    return obj


# ----- BRA API under /api/v1/drs (same paths and shapes as Ferrum where Ferrum has them) -----


@ext_router.get(
    "/objects",
    response_model=list[DrsObject],
    response_model_exclude_none=True,
    summary="List DRS objects (as Ferrum GET /api/v1/drs/objects: an array of DRS objects)",
)
async def list_objects_v1(
    current_user: dict = Depends(get_current_user),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
) -> list[DrsObject]:
    raw = service_list_objects(current_user=current_user, skip=skip, limit=limit)
    out = []
    for item in raw:
        obj = get_object(item["id"], current_user=current_user)
        if obj is not None:
            out.append(obj)
    return out


@ext_router.post(
    "/ingest/file",
    response_model=DrsObject,
    response_model_exclude_none=True,
    status_code=status.HTTP_200_OK,
    summary="Upload a file (as Ferrum POST /api/v1/drs/ingest/file: form fields file and name)",
)
async def ingest_file_v1(
    file: UploadFile = File(...),
    name: str | None = Form(default=None),
    current_user: dict = Depends(get_current_user),
) -> DrsObject:
    filename = (name or file.filename or "upload").strip()
    if filename in (".", ".."):
        filename = "upload"
    object_id = await _store_upload(filename, file, current_user)
    obj = get_object(object_id, current_user=current_user)
    if obj is None:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Object registered but metadata could not be read",
        )
    return obj


@ext_router.post(
    "/ingest/path",
    response_model=DrsObject,
    response_model_exclude_none=True,
    summary="Register a file already in DRS storage (BRA only; Ferrum has no equivalent)",
)
async def ingest_path_v1(
    request: Request,
    name: str = Form("registered"),
    path: str | None = Form(default=None),
    server_path: str | None = Form(default=None),
    current_user: dict = Depends(get_current_user),
) -> DrsObject | Response:
    if not (path or server_path):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="path oder server_path angeben"
        )
    if ferrum_drs_configured():
        # Ferrum is the DRS: upload the file as the caller instead of registering it here.
        source = _file_under_drs_storage(path=path, server_path=server_path)
        return await ingest_file_to_ferrum(request, source, (name or source.name).strip())
    return await register_drs_object(
        name=name,
        file=None,
        path=path,
        server_path=server_path,
        description=None,
        current_user=current_user,
    )


def _file_under_drs_storage(*, path: str | None, server_path: str | None) -> Path:
    """The file ``path`` (relative) or ``server_path`` (absolute) names under DRS storage."""
    base_root = Path(get_settings().drs_storage_path).resolve()
    raw = (server_path or "").strip()
    resolved = Path(raw).resolve() if raw else (base_root / (path or "").strip()).resolve()
    try:
        rel = resolved.relative_to(base_root)
    except ValueError as err:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Pfad nicht erlaubt (muss unter DRS-Speicher liegen)",
        ) from err
    if ".." in rel.parts:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Pfad nicht erlaubt")
    if not resolved.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Datei nicht gefunden: {server_path or path}",
        )
    return resolved


ext_router.add_api_route(
    "/objects/extract-metadata",
    extract_file_metadata,
    methods=["POST"],
    summary="Extract FASTA/VCF header metadata (BRA only)",
)
ext_router.add_api_route(
    "/objects/{object_id:path}/stream",
    stream_drs_object,
    methods=["GET"],
    response_model=None,
    summary="Object bytes (as Ferrum GET /api/v1/drs/objects/{id}/stream; Range supported)",
)
