"""Documents organization API — routes part 1 (13 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.documents.api.organization.shared import (
    ApiError,
    AuthContext,
    DocumentFolder,
    DocumentFolderAssignment,
    DocumentSavedView,
    DocumentsRepository,
    DocumentTag,
    DocumentTagAssignment,
    FolderCreate,
    RenamePayload,
    SavedViewCreate,
    SavedViewUpdate,
    Session,
    TagCreate,
    TagUpdate,
    _saved_view_filter_json,
    _saved_view_filters,
    _scope,
    func,
    generate_uuid7_with_fallback,
    get_auth_context,
    get_db,
    require_permissions,
    require_request_tenant_id,
    router,
    select,
    uuid,
)


@router.get("/tags", dependencies=[Depends(require_permissions("documents:organization:basic"))])
def list_tags(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    usage_rows = db.execute(
        select(DocumentTagAssignment.tag_id, func.count(DocumentTagAssignment.document_id))
        .where(DocumentTagAssignment.tenant_id == auth.tenant_id)
        .group_by(DocumentTagAssignment.tag_id)
    ).all()
    usage = {tag_id: int(count) for tag_id, count in usage_rows}
    return {
        "items": [
            {
                "id": row.id,
                "name": row.name,
                "color": row.color,
                "usage_count": usage.get(row.id, 0),
            }
            for row in db.scalars(
                select(DocumentTag)
                .where(DocumentTag.tenant_id == auth.tenant_id)
                .order_by(DocumentTag.name)
            ).all()
        ]
    }


@router.get(
    "/tags/assignments", dependencies=[Depends(require_permissions("documents:organization:basic"))]
)
def list_tag_assignments(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Return persisted tag assignments for the user's accessible documents."""
    _scope(request_tenant_id, auth, db)
    accessible = DocumentsRepository(db).get_accessible_document_ids(
        tenant_id=auth.tenant_id, user_id=auth.user_id, include_quarantined=True
    )
    rows = (
        db.execute(
            select(DocumentTagAssignment.document_id, DocumentTagAssignment.tag_id).where(
                DocumentTagAssignment.tenant_id == auth.tenant_id,
                DocumentTagAssignment.document_id.in_(accessible),
            )
        ).all()
        if accessible
        else []
    )
    assignments: dict[str, list[uuid.UUID]] = {}
    for document_id, tag_id in rows:
        assignments.setdefault(str(document_id), []).append(tag_id)
    return {
        "items": [
            {"document_id": document_id, "tag_ids": tag_ids}
            for document_id, tag_ids in assignments.items()
        ]
    }


@router.post("/tags", dependencies=[Depends(require_permissions("documents:organization:basic"))])
def create_tag(
    payload: TagCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    tag = DocumentTag(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        name=payload.name.strip(),
        color=payload.color.strip() or "emerald",
    )
    db.add(tag)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="DOCUMENT_TAG_EXISTS",
            message="A tag with this name already exists.",
            status_code=409,
        ) from exc
    return {"id": tag.id, "name": tag.name, "color": tag.color}


@router.patch(
    "/tags/{tag_id}", dependencies=[Depends(require_permissions("documents:organization:basic"))]
)
def rename_tag(
    tag_id: uuid.UUID,
    payload: TagUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    tag = db.scalar(
        select(DocumentTag).where(DocumentTag.id == tag_id, DocumentTag.tenant_id == auth.tenant_id)
    )
    if tag is None:
        raise ApiError(code="DOCUMENT_TAG_NOT_FOUND", message="Tag was not found.", status_code=404)
    tag.name = payload.name.strip()
    tag.color = payload.color.strip() or "emerald"
    db.commit()
    usage_count = (
        db.query(func.count(DocumentTagAssignment.document_id))
        .filter(
            DocumentTagAssignment.tenant_id == auth.tenant_id,
            DocumentTagAssignment.tag_id == tag.id,
        )
        .scalar()
        or 0
    )
    return {"id": tag.id, "name": tag.name, "color": tag.color, "usage_count": int(usage_count)}


@router.delete(
    "/tags/{tag_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:basic"))],
)
def delete_tag(
    tag_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    tag = db.scalar(
        select(DocumentTag).where(DocumentTag.id == tag_id, DocumentTag.tenant_id == auth.tenant_id)
    )
    if tag is None:
        raise ApiError(code="DOCUMENT_TAG_NOT_FOUND", message="Tag was not found.", status_code=404)
    db.delete(tag)
    db.commit()


@router.get("/folders", dependencies=[Depends(require_permissions("documents:organization:basic"))])
def list_folders(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rows = db.scalars(
        select(DocumentFolder)
        .where(DocumentFolder.tenant_id == auth.tenant_id)
        .order_by(DocumentFolder.name)
    ).all()
    return {"items": [{"id": row.id, "name": row.name, "parent_id": row.parent_id} for row in rows]}


@router.post(
    "/folders", dependencies=[Depends(require_permissions("documents:organization:basic"))]
)
def create_folder(
    payload: FolderCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    if (
        payload.parent_id
        and db.scalar(
            select(DocumentFolder.id).where(
                DocumentFolder.id == payload.parent_id, DocumentFolder.tenant_id == auth.tenant_id
            )
        )
        is None
    ):
        raise ApiError(
            code="DOCUMENT_FOLDER_NOT_FOUND",
            message="Parent folder was not found.",
            status_code=404,
        )
    folder = DocumentFolder(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        parent_id=payload.parent_id,
        name=payload.name.strip(),
    )
    db.add(folder)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="DOCUMENT_FOLDER_EXISTS",
            message="A folder with this name already exists here.",
            status_code=409,
        ) from exc
    return {"id": folder.id, "name": folder.name, "parent_id": folder.parent_id}


@router.patch(
    "/folders/{folder_id}",
    dependencies=[Depends(require_permissions("documents:organization:basic"))],
)
def rename_folder(
    folder_id: uuid.UUID,
    payload: RenamePayload,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    folder = db.scalar(
        select(DocumentFolder).where(
            DocumentFolder.id == folder_id, DocumentFolder.tenant_id == auth.tenant_id
        )
    )
    if folder is None:
        raise ApiError(
            code="DOCUMENT_FOLDER_NOT_FOUND", message="Folder was not found.", status_code=404
        )
    folder.name = payload.name.strip()
    db.commit()
    return {"id": folder.id, "name": folder.name, "parent_id": folder.parent_id}


@router.delete(
    "/folders/{folder_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("documents:organization:basic"))],
)
def delete_folder(
    folder_id: uuid.UUID,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    folder = db.scalar(
        select(DocumentFolder).where(
            DocumentFolder.id == folder_id, DocumentFolder.tenant_id == auth.tenant_id
        )
    )
    if folder is None:
        raise ApiError(
            code="DOCUMENT_FOLDER_NOT_FOUND", message="Folder was not found.", status_code=404
        )
    db.delete(folder)
    db.commit()


@router.get(
    "/folders/{folder_id}/documents",
    dependencies=[Depends(require_permissions("documents:organization:basic"))],
)
def list_folder_documents(
    folder_id: str,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    """Return accessible files assigned to a folder; null folder_id returns unfiled files."""
    from app.documents.models.document import Document

    _scope(request_tenant_id, auth, db)
    accessible = DocumentsRepository(db).get_accessible_document_ids(
        tenant_id=auth.tenant_id, user_id=auth.user_id, include_quarantined=True
    )
    try:
        requested_folder_id: uuid.UUID | None = (
            None if folder_id == "unfiled" else uuid.UUID(folder_id)
        )
    except ValueError as exc:
        raise ApiError(
            code="DOCUMENT_FOLDER_NOT_FOUND", message="Folder was not found.", status_code=404
        ) from exc
    assignment_query = select(DocumentFolderAssignment.document_id)
    if requested_folder_id is None:
        assignment_query = assignment_query.where(DocumentFolderAssignment.folder_id.is_not(None))
    else:
        if (
            db.scalar(
                select(DocumentFolder.id).where(
                    DocumentFolder.id == requested_folder_id,
                    DocumentFolder.tenant_id == auth.tenant_id,
                )
            )
            is None
        ):
            raise ApiError(
                code="DOCUMENT_FOLDER_NOT_FOUND", message="Folder was not found.", status_code=404
            )
        assignment_query = assignment_query.where(
            DocumentFolderAssignment.folder_id == requested_folder_id
        )
    assigned_ids = set(
        db.scalars(
            assignment_query.where(DocumentFolderAssignment.tenant_id == auth.tenant_id)
        ).all()
    )
    document_ids = (
        accessible & assigned_ids if requested_folder_id is not None else accessible - assigned_ids
    )
    rows = (
        db.scalars(
            select(Document)
            .where(
                Document.tenant_id == auth.tenant_id,
                Document.id.in_(document_ids),
                Document.is_deleted.is_(False),
            )
            .order_by(Document.filename)
        ).all()
        if document_ids
        else []
    )
    return {
        "items": [
            {
                "document_id": row.id,
                "filename": row.filename,
                "content_type": row.content_type,
                "size_bytes": row.size_bytes,
                "status": row.status,
                "quarantined": row.quarantined,
                "processing_progress": row.processing_progress,
            }
            for row in rows
        ]
    }


@router.get(
    "/saved-views", dependencies=[Depends(require_permissions("documents:organization:advanced"))]
)
def list_saved_views(
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    rows = db.scalars(
        select(DocumentSavedView)
        .where(
            DocumentSavedView.tenant_id == auth.tenant_id, DocumentSavedView.user_id == auth.user_id
        )
        .order_by(DocumentSavedView.name)
    ).all()
    return {
        "items": [
            {
                "id": row.id,
                "name": row.name,
                "filters": _saved_view_filter_json(_saved_view_filters(row.filters)),
                "description": row.description,
            }
            for row in rows
        ]
    }


@router.post(
    "/saved-views", dependencies=[Depends(require_permissions("documents:organization:advanced"))]
)
def create_saved_view(
    payload: SavedViewCreate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    view = DocumentSavedView(
        id=generate_uuid7_with_fallback(),
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        name=payload.name.strip(),
        filters=_saved_view_filter_json(payload.filters),
        description=payload.description.strip(),
    )
    db.add(view)
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise ApiError(
            code="DOCUMENT_SAVED_VIEW_EXISTS",
            message="A saved view with this name already exists.",
            status_code=409,
        ) from exc
    return {
        "id": view.id,
        "name": view.name,
        "filters": _saved_view_filter_json(_saved_view_filters(view.filters)),
        "description": view.description,
    }


@router.patch(
    "/saved-views/{view_id}",
    dependencies=[Depends(require_permissions("documents:organization:advanced"))],
)
def update_saved_view(
    view_id: uuid.UUID,
    payload: SavedViewUpdate,
    request_tenant_id: uuid.UUID = Depends(require_request_tenant_id),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
):
    _scope(request_tenant_id, auth, db)
    view = db.scalar(
        select(DocumentSavedView).where(
            DocumentSavedView.id == view_id,
            DocumentSavedView.tenant_id == auth.tenant_id,
            DocumentSavedView.user_id == auth.user_id,
        )
    )
    if view is None:
        raise ApiError(
            code="DOCUMENT_SAVED_VIEW_NOT_FOUND",
            message="Saved view was not found.",
            status_code=404,
        )
    if payload.name is not None:
        view.name = payload.name.strip()
    if payload.filters is not None:
        view.filters = _saved_view_filter_json(payload.filters)
    if payload.description is not None:
        view.description = payload.description.strip()
    db.commit()
    return {
        "id": view.id,
        "name": view.name,
        "filters": _saved_view_filter_json(_saved_view_filters(view.filters)),
        "description": view.description,
    }
