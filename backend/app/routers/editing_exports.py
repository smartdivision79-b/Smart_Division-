"""Phase 6 endpoints for interactive 2D layout editing, revision restore & PDF/DXF exports."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlmodel import Session, select

from app.core.security import get_current_user, require_project_access
from app.db.session import get_session
from app.models.collaboration import Revision
from app.models.document import Document
from app.models.enums import ProjectRole
from app.models.layout import Layout
from app.models.parcel import Parcel, ParcelGeometryVersion
from app.models.user import User
from app.routers.collaboration import (
    _build_scorecard_for_layout,
    _compute_vote_tally,
    list_approvals,
    list_comments,
)
from app.routers.layouts import build_layout_detail
from app.schemas.editing import (
    DocumentRead,
    LayoutEditCommitRequest,
    LayoutEditPreviewRequest,
    LayoutEditPreviewResponse,
    LayoutExportRequest,
)
from app.schemas.layout import LayoutDetailRead
from app.services.audit import record_audit_event
from app.services.exporter import build_dxf_bytes, build_pdf_bytes
from app.services.fairness import FairnessWeights
from app.services.layout_editor import (
    commit_layout_edits,
    preview_layout_edits,
    restore_layout_from_revision,
)
from app.services.storage import (
    create_short_lived_download_token,
    read_private_bytes,
    save_private_bytes,
    verify_short_lived_download_token,
)

router = APIRouter(tags=["editing_and_exports"])

ALLOWED_EXPORT_EXTENSIONS = {".pdf", ".dxf"}


def _get_editable_layout(session: Session, layout_id: str, current_user: User) -> Layout:
    layout = session.get(Layout, layout_id)
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found.")
    require_project_access(
        session,
        layout.project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER, ProjectRole.PROFESSIONAL_EDITOR},
    )
    return layout


def _doc_to_read(doc: Document, user_id: str) -> DocumentRead:
    token = create_short_lived_download_token(doc_id=doc.id, user_id=user_id, expires_seconds=300)
    return DocumentRead(
        id=doc.id,
        project_id=doc.project_id,
        layout_id=doc.layout_id,
        layout_version=doc.layout_version,
        type=doc.type,
        filename=doc.filename,
        checksum=doc.checksum,
        file_size_bytes=doc.file_size_bytes,
        generated_at=doc.generated_at,
        metadata_json=doc.metadata_json,
        download_url=f"/documents/download?token={token}",
    )


@router.post("/layouts/{layout_id}/edit-preview", response_model=LayoutEditPreviewResponse)
def preview_layout_edit_endpoint(
    layout_id: str,
    payload: LayoutEditPreviewRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutEditPreviewResponse:
    """Recompute plot areas, perimeters, frontages, and validation checks without saving."""
    layout = _get_editable_layout(session, layout_id, current_user)
    return preview_layout_edits(session, layout=layout, payload=payload)


@router.post("/layouts/{layout_id}/commit-edit", response_model=LayoutDetailRead)
def commit_layout_edit_endpoint(
    layout_id: str,
    payload: LayoutEditCommitRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutDetailRead:
    """Validate and persist manual 2D geometry edits, bump layout version, and snapshot revision."""
    layout = _get_editable_layout(session, layout_id, current_user)
    updated = commit_layout_edits(
        session, layout=layout, current_user=current_user, payload=payload
    )
    return build_layout_detail(session, updated)


@router.patch("/layouts/{layout_id}/geometry", response_model=LayoutDetailRead)
def patch_layout_geometry_endpoint(
    layout_id: str,
    payload: LayoutEditCommitRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutDetailRead:
    """Update layout geometry via PATCH alias using the exact same validation & commit rules."""
    layout = _get_editable_layout(session, layout_id, current_user)
    updated = commit_layout_edits(
        session, layout=layout, current_user=current_user, payload=payload
    )
    return build_layout_detail(session, updated)


@router.post("/layouts/{layout_id}/restore-revision/{revision_id}", response_model=LayoutDetailRead)
def restore_layout_revision_endpoint(
    layout_id: str,
    revision_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> LayoutDetailRead:
    """Restore layout plots, roads, and shared areas from an immutable historical revision."""
    layout = _get_editable_layout(session, layout_id, current_user)
    revision = session.get(Revision, revision_id)
    if revision is None or revision.layout_id != layout.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found for layout."
        )
    restored = restore_layout_from_revision(
        session, layout=layout, revision=revision, current_user=current_user
    )
    return build_layout_detail(session, restored)


@router.post(
    "/layouts/{layout_id}/exports",
    response_model=DocumentRead,
    status_code=status.HTTP_201_CREATED,
)
def export_layout_document(
    layout_id: str,
    payload: LayoutExportRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> DocumentRead:
    """Generate and privately store a PDF planning report or DXF CAD file for a layout."""
    layout = session.get(Layout, layout_id)
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found.")

    project, _ = require_project_access(session, layout.project_id, current_user)
    parcel = session.get(Parcel, layout.parcel_id)
    parcel_ver = session.get(ParcelGeometryVersion, layout.parcel_version_id)
    if parcel is None or parcel_ver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Associated parcel geometry missing."
        )

    detail = build_layout_detail(session, layout)
    safe_slug = "".join(c if c.isalnum() else "_" for c in layout.name).strip("_").lower()[:40]

    if payload.format == "dxf":
        content = build_dxf_bytes(
            project=project,
            parcel=parcel,
            parcel_ver=parcel_ver,
            layout_detail=detail,
        )
        filename = f"{safe_slug}_v{layout.version}.dxf"
    else:
        scorecard = _build_scorecard_for_layout(session, layout, FairnessWeights())
        comments = list_comments(
            project_id=project.id,
            layout_id=layout.id,
            plot_id=None,
            current_user=current_user,
            session=session,
        )
        vote_tally = _compute_vote_tally(session, project)
        approvals = list_approvals(
            project_id=project.id,
            current_user=current_user,
            session=session,
        )
        content = build_pdf_bytes(
            project=project,
            parcel=parcel,
            parcel_ver=parcel_ver,
            layout_detail=detail,
            scorecard=scorecard,
            comments=comments,
            vote_tally=vote_tally,
            approvals=approvals,
        )
        filename = f"{safe_slug}_v{layout.version}.pdf"

    storage_key, checksum, size_bytes = save_private_bytes(
        project_id=project.id,
        subdir="exports",
        original_filename=filename,
        content=content,
        allowed_extensions=ALLOWED_EXPORT_EXTENSIONS,
        max_bytes=25 * 1024 * 1024,
    )

    doc_meta: dict[str, Any] = {
        "projected_crs": detail.projected_crs,
        "layout_name": detail.name,
        "layout_status": detail.status.value,
        "parcel_version": parcel.active_version,
        "disclaimer": (
            "Conceptual planning proposal only - not a certified cadastral survey or "
            "statutory approval."
        ),
    }
    doc = Document(
        project_id=project.id,
        layout_id=layout.id,
        layout_version=layout.version,
        type=payload.format,
        filename=filename,
        storage_key=storage_key,
        checksum=checksum,
        file_size_bytes=size_bytes,
        created_by=current_user.id,
        metadata_json=doc_meta,
    )
    session.add(doc)
    session.flush()

    record_audit_event(
        session,
        project_id=project.id,
        actor_id=current_user.id,
        event_type="document.exported",
        object_type="document",
        object_id=doc.id,
        after={
            "layout_id": layout.id,
            "layout_version": layout.version,
            "format": payload.format,
            "checksum": checksum,
        },
    )
    session.commit()
    session.refresh(doc)
    return _doc_to_read(doc, current_user.id)


@router.get("/projects/{project_id}/documents", response_model=list[DocumentRead])
def list_project_documents(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[DocumentRead]:
    """List exported PDF/DXF documents generated for a project."""
    require_project_access(session, project_id, current_user)
    docs = session.exec(
        select(Document)
        .where(Document.project_id == project_id)
        .order_by(Document.generated_at.desc())
    ).all()
    return [_doc_to_read(d, current_user.id) for d in docs]


@router.get("/documents/download")
def download_export_via_token(
    token: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Download an exported PDF/DXF file using a short-lived signed token and project RBAC."""
    doc_id, token_uid = verify_short_lived_download_token(token)
    if token_uid != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Download link belongs to a different user.",
        )
    return download_export_document(doc_id=doc_id, current_user=current_user, session=session)


@router.get("/documents/{doc_id}")
def download_export_document(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Serve an exported PDF or DXF file only to authorized project members."""
    doc = session.get(Document, doc_id)
    if doc is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    require_project_access(session, doc.project_id, current_user)
    raw = read_private_bytes(doc.storage_key)
    media_type = "application/pdf" if doc.type == "pdf" else "application/dxf"
    return Response(
        content=raw,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{doc.filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
