"""Layout revision snapshots and stale-vote invalidation helpers."""

from sqlalchemy import func
from sqlmodel import Session, select

from app.models.collaboration import Revision, Vote
from app.models.enums import VoteStatus
from app.models.layout import (
    Layout,
    LayoutValidation,
    Plot,
    PlotGeometryVersion,
    Road,
    SharedArea,
)
from app.models.user import utc_now


def create_layout_revision(
    session: Session,
    *,
    layout: Layout,
    actor_id: str,
    summary: str,
) -> Revision:
    """Persist an immutable numbered snapshot of the layout and its plot geometries."""
    max_rev = session.exec(
        select(func.coalesce(func.max(Revision.revision_number), 0)).where(
            Revision.layout_id == layout.id
        )
    ).one()
    next_rev = int(max_rev) + 1

    plots = session.exec(
        select(Plot).where(Plot.layout_id == layout.id).order_by(Plot.plot_label.asc())
    ).all()
    plot_snaps = []
    for p in plots:
        gv = session.exec(
            select(PlotGeometryVersion).where(
                PlotGeometryVersion.plot_id == p.id,
                PlotGeometryVersion.version == p.active_version,
            )
        ).first()
        plot_snaps.append(
            {
                "plot_id": p.id,
                "owner_id": p.owner_id,
                "plot_label": p.plot_label,
                "target_area": p.target_area,
                "actual_area": p.actual_area,
                "perimeter_m": p.perimeter_m,
                "frontage_m": p.frontage_m,
                "active_version": p.active_version,
                "geometry_geojson": gv.geometry_geojson if gv else {},
                "display_wgs84_geojson": gv.display_wgs84_geojson if gv else None,
            }
        )

    roads = session.exec(select(Road).where(Road.layout_id == layout.id)).all()
    shared = session.exec(select(SharedArea).where(SharedArea.layout_id == layout.id)).all()
    validations = session.exec(
        select(LayoutValidation).where(LayoutValidation.layout_id == layout.id)
    ).all()

    snapshot = {
        "layout_id": layout.id,
        "layout_version": layout.version,
        "name": layout.name,
        "status": layout.status.value,
        "mode": layout.mode.value,
        "shared_area_policy": layout.shared_area_policy.value,
        "plots": plot_snaps,
        "roads": [
            {
                "road_type": r.road_type,
                "width": r.width,
                "area": r.area,
                "geometry_geojson": r.geometry_geojson,
                "display_wgs84_geojson": r.display_wgs84_geojson,
                "source": r.source,
            }
            for r in roads
        ],
        "shared_areas": [
            {
                "type": s.type,
                "area": s.area,
                "geometry_geojson": s.geometry_geojson,
                "display_wgs84_geojson": s.display_wgs84_geojson,
                "allocation_policy": s.allocation_policy,
            }
            for s in shared
        ],
        "validations": [
            {
                "check_type": v.check_type,
                "status": v.status.value,
                "severity": v.severity.value,
                "details_json": v.details_json,
            }
            for v in validations
        ],
    }

    rev = Revision(
        project_id=layout.project_id,
        layout_id=layout.id,
        revision_number=next_rev,
        snapshot_ref=snapshot,
        summary=summary,
        created_by=actor_id,
    )
    session.add(rev)
    return rev


def invalidate_stale_votes_for_layout(session: Session, *, layout: Layout) -> int:
    """Mark active votes targeting older versions of `layout` as stale."""
    stale_votes = session.exec(
        select(Vote).where(
            Vote.layout_id == layout.id,
            Vote.vote_status == VoteStatus.ACTIVE,
            Vote.layout_version != layout.version,
        )
    ).all()
    now = utc_now()
    for v in stale_votes:
        v.vote_status = VoteStatus.STALE
        v.updated_at = now
        session.add(v)
    return len(stale_votes)
