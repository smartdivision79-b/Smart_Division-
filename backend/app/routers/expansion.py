"""Phase 7 expansion API routes: 3D twin, building concepts, terrain, drainage & costs."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlmodel import Session, select

from app.core.security import get_current_user, require_project_access
from app.db.session import get_session
from app.models.enums import ProjectRole
from app.models.expansion import TerrainDataset
from app.models.layout import Layout, Plot
from app.models.parcel import Parcel
from app.models.user import User
from app.schemas.expansion import (
    BuildingConceptCreate,
    BuildingConceptRead,
    CostScenarioCreate,
    CostSummaryResponse,
    DrainageScreeningRead,
    Model3DResponse,
    TerrainDatasetRead,
    TerrainJsonGridUpload,
)
from app.services.phase7_concepts import (
    analyze_terrain_grid,
    assemble_model_3d,
    compute_and_store_cost_scenario,
    create_building_concept,
    get_layout_cost_summary,
    run_drainage_screening,
)

router = APIRouter(tags=["expansion_3d_concepts"])


def _get_layout_for_member(
    session: Session, layout_id: str, current_user: User, *, write_required: bool = False
) -> tuple[Layout, object]:
    layout = session.get(Layout, layout_id)
    if layout is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Layout not found.")
    allowed = (
        {ProjectRole.PROJECT_OWNER, ProjectRole.PROFESSIONAL_EDITOR, ProjectRole.PARTICIPANT}
        if write_required
        else None
    )
    project, _ = require_project_access(
        session, layout.project_id, current_user, allowed_roles=allowed
    )
    return layout, project


@router.get("/layouts/{layout_id}/model-3d", response_model=Model3DResponse)
def get_layout_model_3d(
    layout_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Model3DResponse:
    """Return 3D-ready geometry synchronized with the authoritative 2D layout & terrain."""
    layout, _ = _get_layout_for_member(session, layout_id, current_user)
    return assemble_model_3d(session, layout=layout)


@router.post(
    "/plots/{plot_id}/building-concepts",
    response_model=BuildingConceptRead,
    status_code=status.HTTP_201_CREATED,
)
def post_building_concept(
    plot_id: str,
    payload: BuildingConceptCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> BuildingConceptRead:
    """Place a preliminary conceptual building inside plot setbacks with clear disclaimers."""
    plot = session.get(Plot, plot_id)
    if plot is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plot not found.")
    layout = session.get(Layout, plot.layout_id)
    assert layout is not None
    require_project_access(
        session,
        layout.project_id,
        current_user,
        allowed_roles={
            ProjectRole.PROJECT_OWNER,
            ProjectRole.PROFESSIONAL_EDITOR,
            ProjectRole.PARTICIPANT,
        },
    )
    return create_building_concept(
        session, plot=plot, layout=layout, current_user=current_user, payload=payload
    )


@router.post(
    "/parcels/{parcel_id}/terrain-analysis",
    response_model=TerrainDatasetRead,
    status_code=status.HTTP_201_CREATED,
)
def post_terrain_analysis(
    parcel_id: str,
    payload: TerrainJsonGridUpload,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> TerrainDatasetRead:
    """Analyze uploaded DEM elevation grid for slope, contours, and downhill flow paths."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")
    require_project_access(
        session,
        parcel.project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER, ProjectRole.PROFESSIONAL_EDITOR},
    )
    return analyze_terrain_grid(session, parcel=parcel, current_user=current_user, payload=payload)


@router.get("/parcels/{parcel_id}/terrain", response_model=TerrainDatasetRead | None)
def get_parcel_terrain(
    parcel_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> TerrainDatasetRead | None:
    """Fetch the latest uploaded terrain elevation dataset for a parcel, if any."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")
    require_project_access(session, parcel.project_id, current_user)
    ds = session.exec(
        select(TerrainDataset)
        .where(TerrainDataset.parcel_id == parcel.id)
        .order_by(TerrainDataset.created_at.desc())
    ).first()
    if ds is None:
        return None
    return TerrainDatasetRead(
        id=ds.id,
        parcel_id=ds.parcel_id,
        resolution=ds.resolution,
        vertical_datum=ds.vertical_datum,
        source=ds.source,
        date=ds.date,
        metadata_json=ds.metadata_json,
        created_at=ds.created_at,
    )


@router.post("/layouts/{layout_id}/drainage-screening", response_model=DrainageScreeningRead)
def post_drainage_screening(
    layout_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> DrainageScreeningRead:
    """Run preliminary flow-path and low-lying zone screening over layout polygons."""
    layout, _ = _get_layout_for_member(session, layout_id, current_user)
    return run_drainage_screening(session, layout=layout)


@router.post(
    "/layouts/{layout_id}/cost-estimates",
    response_model=CostSummaryResponse,
    status_code=status.HTTP_201_CREATED,
)
def post_cost_estimates(
    layout_id: str,
    payload: CostScenarioCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> CostSummaryResponse:
    """Compute and store preliminary cost & comparable-value scenarios with user overrides."""
    layout, project = _get_layout_for_member(session, layout_id, current_user, write_required=True)
    return compute_and_store_cost_scenario(
        session,
        project=project,  # type: ignore[arg-type]
        layout=layout,
        current_user=current_user,
        payload=payload,
    )


@router.get("/layouts/{layout_id}/cost-estimates", response_model=CostSummaryResponse)
def get_cost_estimates(
    layout_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> CostSummaryResponse:
    """Fetch stored preliminary cost estimates and value scenarios for a layout."""
    layout, project = _get_layout_for_member(session, layout_id, current_user)
    return get_layout_cost_summary(
        session,
        project=project,  # type: ignore[arg-type]
        layout=layout,
    )
