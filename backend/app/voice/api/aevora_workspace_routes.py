"""Aevora workspace file & folder management HTTP endpoints."""

from __future__ import annotations

import mimetypes
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Response, UploadFile

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.config import get_settings
from app.core.errors import ApiError
from app.voice.schemas.aevora import (
    AevoraFileEditRequest,
    AevoraFileWriteRequest,
    AevoraFolderCreateRequest,
    AevoraPathMoveRequest,
)
from app.voice.services.aevora_workspace import AevoraWorkspaceService

router = APIRouter()


@router.get("/files", dependencies=[Depends(require_permissions("queries:run"))])
def list_aevora_files(
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, list[dict[str, Any]]]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    return {"items": ws.list_files()}


@router.post("/folders", dependencies=[Depends(require_permissions("queries:run"))])
def create_aevora_folder(
    payload: AevoraFolderCreateRequest,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        return ws.create_folder(payload.path)
    except ValueError as exc:
        raise ApiError(code="INVALID_PATH", message=str(exc), status_code=400) from exc


@router.post("/files/rename", dependencies=[Depends(require_permissions("queries:run"))])
def rename_aevora_path(
    payload: AevoraPathMoveRequest,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        moved = ws.rename_path(payload.src, payload.dst)
    except ValueError as exc:
        raise ApiError(code="INVALID_PATH", message=str(exc), status_code=400) from exc
    if moved is None:
        raise ApiError(code="FILE_NOT_FOUND", message="Source path not found.", status_code=404)
    return moved


@router.post("/files/copy", dependencies=[Depends(require_permissions("queries:run"))])
def copy_aevora_path(
    payload: AevoraPathMoveRequest,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        copied = ws.copy_path(payload.src, payload.dst)
    except ValueError as exc:
        raise ApiError(code="INVALID_PATH", message=str(exc), status_code=400) from exc
    if copied is None:
        raise ApiError(code="FILE_NOT_FOUND", message="Source path not found.", status_code=404)
    return copied


@router.post("/files/edit", dependencies=[Depends(require_permissions("queries:run"))])
def edit_aevora_file(
    payload: AevoraFileEditRequest,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        edited = ws.edit_file(
            payload.path,
            payload.target_text,
            payload.replacement,
        )
    except ValueError as exc:
        raise ApiError(code="INVALID_EDIT", message=str(exc), status_code=400) from exc
    if edited is None:
        raise ApiError(code="FILE_NOT_FOUND", message="File not found.", status_code=404)
    return edited


@router.post(
    "/files/upload",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def upload_aevora_file(
    file: Annotated[UploadFile, File(...)],
    folder: str = "",
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    raw = await file.read()
    name = file.filename or "upload.bin"
    rel_path = f"{folder.strip().strip('/')}/{name}" if folder.strip().strip("/") else name
    try:
        return ws.save_file_bytes(rel_path, raw)
    except ValueError as exc:
        raise ApiError(code="INVALID_FILENAME", message=str(exc), status_code=400) from exc


@router.get(
    "/files/{filepath:path}/raw",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def read_aevora_file_raw(
    filepath: str,
    auth: AuthContext = Depends(get_auth_context),
) -> Response:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        raw = ws.read_file_bytes(filepath)
    except ValueError as exc:
        raise ApiError(code="INVALID_FILENAME", message=str(exc), status_code=400) from exc
    if raw is None:
        raise ApiError(code="FILE_NOT_FOUND", message="File not found.", status_code=404)
    content, safe_name = raw
    mime_type = mimetypes.guess_type(safe_name)[0] or "application/octet-stream"
    return Response(
        content=content,
        media_type=mime_type,
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/files/{filepath:path}/preview",
    dependencies=[Depends(require_permissions("queries:run"))],
    response_model=None,
)
def preview_aevora_file(
    filepath: str,
    ocr: bool = False,
    output: str = "json",
    auth: AuthContext = Depends(get_auth_context),
) -> Any:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        if output == "pdf":
            pdf_bytes = ws.convert_to_pdf_bytes(filepath)
            if pdf_bytes is None:
                raise ApiError(
                    code="PREVIEW_UNAVAILABLE",
                    message="LibreOffice PDF preview is unavailable for this file.",
                    status_code=404,
                )
            return Response(
                content=pdf_bytes,
                media_type="application/pdf",
                headers={
                    "Content-Disposition": 'inline; filename="preview.pdf"',
                    "X-Content-Type-Options": "nosniff",
                },
            )
        preview = ws.extract_preview(filepath, ocr=ocr)
    except ValueError as exc:
        raise ApiError(code="INVALID_FILENAME", message=str(exc), status_code=400) from exc
    if preview is None:
        raise ApiError(code="FILE_NOT_FOUND", message="File not found.", status_code=404)
    return preview


@router.get(
    "/files/{filepath:path}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def read_aevora_file(
    filepath: str,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        data = ws.read_file(filepath)
    except ValueError as exc:
        raise ApiError(code="INVALID_FILENAME", message=str(exc), status_code=400) from exc
    if data is None:
        raise ApiError(code="FILE_NOT_FOUND", message="File not found.", status_code=404)
    return data


@router.put(
    "/files/{filepath:path}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def save_aevora_file(
    filepath: str,
    payload: AevoraFileWriteRequest,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        return ws.save_file(filepath, payload.content)
    except ValueError as exc:
        raise ApiError(code="INVALID_FILENAME", message=str(exc), status_code=400) from exc


@router.delete(
    "/files/{filepath:path}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def delete_aevora_file(
    filepath: str,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, bool]:
    ws = AevoraWorkspaceService(get_settings(), tenant_id=auth.tenant_id, user_id=auth.user_id)
    try:
        deleted = ws.delete_file(filepath)
    except ValueError as exc:
        raise ApiError(code="INVALID_FILENAME", message=str(exc), status_code=400) from exc
    if not deleted:
        raise ApiError(code="FILE_NOT_FOUND", message="File not found.", status_code=404)
    return {"deleted": True}
