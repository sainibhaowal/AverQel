"""DeepSpace library API — routes part 4 (8 endpoints)."""

from __future__ import annotations

from fastapi import Depends

from app.deepspace.api.library.shared import (
    ApiError,
    AuthContext,
    DatasetAggregateResponse,
    DatasetAggregateSchema,
    DatasetChartSchema,
    DatasetDerivativeService,
    DatasetJoinResponse,
    DatasetJoinSchema,
    DatasetQueryResponse,
    DatasetQuerySchema,
    DeepSpaceTaskLoopStore,
    DeepSpaceWorkspaceFile,
    PlainTextResponse,
    Query,
    Session,
    Settings,
    StorageService,
    StorageServiceError,
    StreamingResponse,
    WorkspaceCsvPageSchema,
    WorkspaceFileSchema,
    _content_disposition,
    _content_type_for_name,
    _conversation,
    _library_file_payload,
    _owned_file,
    _serialize_file,
    csv,
    get_auth_context,
    get_db,
    get_settings,
    io,
    json,
    read_archive_entry,
    require_permissions,
    router,
    uuid,
)


@router.get(
    "/{conversation_id}/files/{file_id}/content",
    response_model=None,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def stream_workspace_file_content(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    download: bool = Query(default=False),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse | PlainTextResponse:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    disposition = "attachment" if download else "inline"
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
        "Content-Disposition": _content_disposition(disposition=disposition, filename=file.name),
    }
    payload = _library_file_payload(file=file, settings=settings)
    if not file.is_binary:
        return PlainTextResponse(
            payload.decode("utf-8", errors="replace"),
            media_type=file.content_type,
            headers=headers,
        )
    headers["Content-Length"] = str(len(payload))
    return StreamingResponse(iter([payload]), media_type=file.content_type, headers=headers)


@router.get(
    "/{conversation_id}/files/{file_id}/csv-page",
    response_model=WorkspaceCsvPageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def read_workspace_csv_page(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    offset: int = Query(default=0, ge=0, le=10_000_000),
    limit: int = Query(default=200, ge=1, le=500),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkspaceCsvPageSchema:
    """Return one bounded CSV page without returning the full data set to the browser."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    if file.content_type not in {"text/csv", "text/x-csv", "text/tab-separated-values"}:
        raise ApiError(
            code="INVALID_REQUEST", message="The selected file is not a CSV table.", status_code=422
        )
    profile = (
        file.metadata_json.get("dataset_profile") if isinstance(file.metadata_json, dict) else None
    )
    if isinstance(profile, dict) and profile.get("status") == "ready":
        result = DatasetDerivativeService(settings).query(
            profile=profile,
            columns=None,
            limit=limit,
            offset=offset,
            order_by=None,
            descending=False,
        )
        columns = [str(column) for column in result["columns"]]
        parquet_rows = [
            ["" if value is None else str(value) for value in row.values()]
            for row in result["rows"]
        ]
        return WorkspaceCsvPageSchema(
            columns=columns,
            rows=parquet_rows,
            offset=offset,
            limit=limit,
            has_more=bool(result["has_more"]),
        )
    delimiter = "\t" if file.content_type == "text/tab-separated-values" else ","
    payload = _library_file_payload(file=file, settings=settings)
    # csv.reader handles quoted newlines and escaped delimiters correctly. Only
    # the requested page plus one sentinel row is retained in the response.
    reader = csv.reader(
        io.TextIOWrapper(io.BytesIO(payload), encoding="utf-8-sig", errors="replace", newline=""),
        delimiter=delimiter,
    )
    columns = next(reader, [])
    for _ in range(offset):
        if next(reader, None) is None:
            return WorkspaceCsvPageSchema(
                columns=columns, rows=[], offset=offset, limit=limit, has_more=False
            )
    rows: list[list[str]] = []
    for _ in range(limit):
        row = next(reader, None)
        if row is None:
            return WorkspaceCsvPageSchema(
                columns=columns, rows=rows, offset=offset, limit=limit, has_more=False
            )
        rows.append(row[:50])
    return WorkspaceCsvPageSchema(
        columns=columns[:50],
        rows=rows,
        offset=offset,
        limit=limit,
        has_more=next(reader, None) is not None,
    )


@router.post(
    "/{conversation_id}/files/{file_id}/dataset-query",
    response_model=DatasetQueryResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def query_workspace_dataset(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    payload: DatasetQuerySchema,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DatasetQueryResponse:
    """Serve bounded read-only dataset pages from a private Parquet derivative."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    profile = (
        file.metadata_json.get("dataset_profile") if isinstance(file.metadata_json, dict) else None
    )
    if not isinstance(profile, dict) or profile.get("status") != "ready":
        raise ApiError(
            code="DATASET_NOT_READY", message="Dataset is still processing.", status_code=409
        )
    result = DatasetDerivativeService(settings).query(
        profile=profile,
        columns=payload.columns,
        limit=payload.limit,
        offset=payload.offset,
        order_by=payload.order_by,
        descending=payload.descending,
        filters=[item.model_dump() for item in payload.filters],
    )
    return DatasetQueryResponse(**result)


@router.post(
    "/{conversation_id}/files/{file_id}/dataset-aggregate",
    response_model=DatasetAggregateResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def aggregate_workspace_dataset(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    payload: DatasetAggregateSchema,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DatasetAggregateResponse:
    """Return a bounded server-side aggregate suitable for a table or chart."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    profile = (
        file.metadata_json.get("dataset_profile") if isinstance(file.metadata_json, dict) else None
    )
    if not isinstance(profile, dict) or profile.get("status") != "ready":
        raise ApiError(
            code="DATASET_NOT_READY", message="Dataset is still processing.", status_code=409
        )
    return DatasetAggregateResponse(
        **DatasetDerivativeService(settings).aggregate(
            profile=profile,
            metric=payload.metric,
            column=payload.column,
            group_by=payload.group_by,
            filters=[item.model_dump() for item in payload.filters],
            limit=payload.limit,
        )
    )


@router.post(
    "/{conversation_id}/files/{file_id}/dataset-chart",
    response_model=WorkspaceFileSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def create_workspace_dataset_chart(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    payload: DatasetChartSchema,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> WorkspaceFileSchema:
    """Persist a reusable chart-data artifact from a bounded server-side aggregate."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    profile = (
        file.metadata_json.get("dataset_profile") if isinstance(file.metadata_json, dict) else None
    )
    if not isinstance(profile, dict) or profile.get("status") != "ready":
        raise ApiError(
            code="DATASET_NOT_READY", message="Dataset is still processing.", status_code=409
        )
    aggregate = DatasetDerivativeService(settings).aggregate(
        profile=profile,
        metric=payload.metric,
        column=payload.column,
        group_by=payload.group_by,
        filters=[item.model_dump() for item in payload.filters],
        limit=payload.limit,
    )
    series = [
        {"label": str(row.get("group", index + 1)), "value": row.get("value")}
        for index, row in enumerate(aggregate["rows"])
    ]
    content = json.dumps(
        {"chart_type": payload.chart_type, "title": payload.title, "series": series},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    result = DeepSpaceTaskLoopStore(db).write_workspace_file(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        filename=payload.filename,
        content=content,
    )
    artifact = db.get(DeepSpaceWorkspaceFile, uuid.UUID(str(result["id"])))
    if artifact is None:
        raise ApiError(
            code="INTERNAL_SERVER_ERROR",
            message="Chart artifact could not be saved.",
            status_code=500,
        )
    return _serialize_file(artifact, include_content=True)


@router.post(
    "/{conversation_id}/files/{file_id}/dataset-join",
    response_model=DatasetJoinResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def join_workspace_datasets(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    payload: DatasetJoinSchema,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> DatasetJoinResponse:
    """Join two user-owned, same-conversation derivatives without exposing SQL."""
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    left = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    right = _owned_file(
        db=db, auth=auth, conversation_id=conversation_id, file_id=payload.right_file_id
    )
    left_profile = (
        left.metadata_json.get("dataset_profile") if isinstance(left.metadata_json, dict) else None
    )
    right_profile = (
        right.metadata_json.get("dataset_profile")
        if isinstance(right.metadata_json, dict)
        else None
    )
    if (
        not isinstance(left_profile, dict)
        or left_profile.get("status") != "ready"
        or not isinstance(right_profile, dict)
        or right_profile.get("status") != "ready"
    ):
        raise ApiError(
            code="DATASET_NOT_READY",
            message="Both datasets must finish processing first.",
            status_code=409,
        )
    result = DatasetDerivativeService(settings).join(
        left_profile=left_profile,
        right_profile=right_profile,
        left_on=payload.left_on,
        right_on=payload.right_on,
        left_columns=payload.left_columns,
        right_columns=payload.right_columns,
        join_type=payload.join_type,
        limit=payload.limit,
    )
    return DatasetJoinResponse(**result)


@router.get(
    "/{conversation_id}/files/{file_id}/archive/{entry_name:path}",
    response_model=None,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def read_workspace_archive_entry(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    entry_name: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse | PlainTextResponse:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    if file.content_type != "application/zip" or not file.storage_bucket or not file.storage_key:
        raise ApiError(
            code="INVALID_REQUEST",
            message="The selected Library file is not a ZIP archive.",
            status_code=422,
        )
    try:
        archive = StorageService(settings).get_bytes(
            bucket=file.storage_bucket, object_key=file.storage_key
        )
        payload = read_archive_entry(archive, entry_name)
    except StorageServiceError as exc:
        raise ApiError(code=exc.code, message=exc.message, status_code=503) from exc
    content_type = _content_type_for_name(entry_name)
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
    }
    if content_type.startswith(
        ("text/", "application/json", "application/xml", "application/yaml")
    ):
        return PlainTextResponse(
            payload.decode("utf-8", errors="replace"),
            media_type=content_type,
            headers=headers,
        )
    headers["Content-Length"] = str(len(payload))
    return StreamingResponse(iter([payload]), media_type=content_type, headers=headers)


@router.delete(
    "/{conversation_id}/files/{file_id}",
    status_code=204,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def delete_workspace_file(
    conversation_id: uuid.UUID,
    file_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> None:
    _conversation(db=db, auth=auth, conversation_id=conversation_id)
    file = _owned_file(db=db, auth=auth, conversation_id=conversation_id, file_id=file_id)
    if file.storage_bucket and file.storage_key:
        StorageService(settings).delete_object(
            bucket=file.storage_bucket, object_key=file.storage_key
        )
    db.delete(file)
    db.commit()
