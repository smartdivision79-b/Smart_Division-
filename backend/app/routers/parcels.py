"""Parcel intake, GIS boundary drafts, manual shapes, attachments, and exports."""

import hashlib
import json
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from shapely.geometry import shape
from sqlalchemy import func
from sqlmodel import Session, select

from app.core.security import TECHNICAL_EDITOR_ROLES, get_current_user, require_project_access
from app.db.session import get_session
from app.models.enums import (
    AreaUnit,
    LandIdentificationMethod,
    LandRegistrationStatus,
    LandShapeType,
    ParcelSourceStatus,
    ProjectRole,
    SurveyVerificationStatus,
    ValidationStatus,
)
from app.models.parcel import (
    Parcel,
    ParcelAttachment,
    ParcelGeometryVersion,
    ParcelRegistration,
    SurveyDocument,
    SurveyVerificationRecord,
)
from app.models.project import Project
from app.models.user import User, utc_now
from app.schemas.parcel import (
    DownloadLinkResponse,
    ManualShapePreviewRequest,
    ManualShapePreviewResponse,
    ParcelAttachmentRead,
    ParcelBoundaryDraftRequest,
    ParcelCreate,
    ParcelGeometryResponse,
    ParcelGeometryVersionRead,
    ParcelRead,
    ParcelRegistrationInput,
    ParcelRegistrationRead,
    SiteFeaturesUpdate,
    SurveyDocumentRead,
    SurveyVerificationDecisionInput,
    SurveyVerificationRecordRead,
)
from app.services.audit import record_audit_event
from app.services.exporter import generate_parcel_summary_pdf_bytes
from app.services.geometry_crs import (
    LOCAL_METRIC_CRS,
    GeometryValidationError,
    build_synthetic_rectangle_geojson,
    process_parcel_geojson,
    validate_and_measure_site_features,
)
from app.services.manual_shapes import ManualShapeError, build_manual_shape
from app.services.storage import (
    create_short_lived_download_token,
    read_private_bytes,
    read_survey_bytes,
    save_parcel_attachment_bytes,
    save_survey_bytes,
    verify_short_lived_download_token,
)
from app.services.units import convert_area_to_sqm, convert_sqm_to_all_units

router = APIRouter(tags=["parcels"])

MAX_BOUNDARY_AUDIT_SNAPSHOT = 10


def _reg_to_read(reg: ParcelRegistration | None) -> ParcelRegistrationRead | None:
    if reg is None:
        return None
    return ParcelRegistrationRead(
        id=reg.id,
        parcel_id=reg.parcel_id,
        project_id=reg.project_id,
        registration_status=reg.registration_status,
        is_draft=reg.is_draft,
        identification_method=reg.identification_method,
        land_description=reg.land_description,
        preferred_area_unit=reg.preferred_area_unit,
        country=reg.country,
        state=reg.state,
        district=reg.district,
        mandal_taluk=reg.mandal_taluk,
        village=reg.village,
        city=reg.city,
        pin_code=reg.pin_code,
        centroid_lat=reg.centroid_lat,
        centroid_lon=reg.centroid_lon,
        location_source=reg.location_source,
        location_confidence=reg.location_confidence,
        survey_number=reg.survey_number,
        subdivision_number=reg.subdivision_number,
        shape_type=reg.shape_type,
        manual_dimensions_json=reg.manual_dimensions_json,
        submitted_coordinates_json=reg.submitted_coordinates_json,
        land_category=reg.land_category,
        road_access=reg.road_access,
        water_availability=reg.water_availability,
        irrigation_source=reg.irrigation_source,
        soil_type=reg.soil_type,
        current_land_use=reg.current_land_use,
        estimated_rate_per_sqm=reg.estimated_rate_per_sqm,
        valuation_source=reg.valuation_source,
        valuation_date=reg.valuation_date,
        verification_source=reg.verification_source,
        verification_date=reg.verification_date,
        verification_notes=reg.verification_notes,
        updated_by=reg.updated_by,
        created_at=reg.created_at,
        updated_at=reg.updated_at,
    )


def _attachment_to_read(att: ParcelAttachment) -> ParcelAttachmentRead:
    return ParcelAttachmentRead(
        id=att.id,
        project_id=att.project_id,
        parcel_id=att.parcel_id,
        category=att.category,
        original_filename=att.original_filename,
        content_type=att.content_type,
        file_size_bytes=att.file_size_bytes,
        checksum=att.checksum,
        notes=att.notes,
        uploaded_by=att.uploaded_by,
        created_at=att.created_at,
    )


def _parcel_to_read(parcel: Parcel, registration: ParcelRegistration | None = None) -> ParcelRead:
    return ParcelRead(
        id=parcel.id,
        project_id=parcel.project_id,
        name=parcel.name,
        source_status=parcel.source_status,
        area_value=parcel.area_value,
        area_unit=parcel.area_unit,
        area_sqm=parcel.area_sqm,
        perimeter_m=parcel.perimeter_m,
        crs=parcel.crs,
        projected_crs=parcel.projected_crs,
        survey_date=parcel.survey_date,
        source_authority=parcel.source_authority,
        stated_accuracy=parcel.stated_accuracy,
        is_verified_geometry=parcel.is_verified_geometry,
        survey_verification_status=parcel.survey_verification_status,
        active_version=parcel.active_version,
        created_by=parcel.created_by,
        created_at=parcel.created_at,
        updated_at=parcel.updated_at,
        unit_conversions=convert_sqm_to_all_units(max(parcel.area_sqm, 0.0)),
        registration=_reg_to_read(registration),
    )


def _doc_to_read(doc: SurveyDocument) -> SurveyDocumentRead:
    return SurveyDocumentRead(
        id=doc.id,
        project_id=doc.project_id,
        parcel_id=doc.parcel_id,
        original_filename=doc.original_filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        checksum=doc.checksum,
        source=doc.source,
        survey_date=doc.survey_date,
        crs=doc.crs,
        units=doc.units,
        stated_accuracy=doc.stated_accuracy,
        uploaded_by=doc.uploaded_by,
        created_at=doc.created_at,
    )


def _version_to_read(ver: ParcelGeometryVersion) -> ParcelGeometryVersionRead:
    edge_lengths: list[float] = []
    bounds: list[float] = []
    centroid: list[float] = []
    if ver.projected_geometry_geojson:
        try:
            processed = process_parcel_geojson(
                ver.projected_geometry_geojson, crs_override=ver.projected_crs
            )
            edge_lengths = processed.edge_lengths_m
            bounds = processed.bounds_projected
            centroid = processed.centroid_projected
        except GeometryValidationError:
            pass

    return ParcelGeometryVersionRead(
        id=ver.id,
        parcel_id=ver.parcel_id,
        version=ver.version,
        is_immutable_source=ver.is_immutable_source,
        geometry_geojson=ver.geometry_geojson,
        projected_geometry_geojson=ver.projected_geometry_geojson,
        display_wgs84_geojson=ver.display_wgs84_geojson,
        site_features_json=ver.site_features_json,
        area_sqm=ver.area_sqm,
        perimeter_m=ver.perimeter_m,
        edge_lengths_m=edge_lengths,
        bounds_projected=bounds,
        centroid_projected=centroid,
        crs=ver.crs,
        projected_crs=ver.projected_crs,
        validation_status=ver.validation_status,
        validation_details_json=ver.validation_details_json,
        source_file_id=ver.source_file_id,
        checksum=ver.checksum,
        notes=ver.notes,
        created_by=ver.created_by,
        created_at=ver.created_at,
    )


def _get_or_create_registration(
    session: Session, *, parcel: Parcel, user_id: str
) -> ParcelRegistration:
    reg = session.exec(
        select(ParcelRegistration).where(ParcelRegistration.parcel_id == parcel.id)
    ).first()
    if reg is not None:
        return reg
    reg = ParcelRegistration(
        parcel_id=parcel.id,
        project_id=parcel.project_id,
        registration_status=LandRegistrationStatus.DRAFT.value,
        is_draft=True,
        identification_method=LandIdentificationMethod.MAP_POLYGON.value,
        preferred_area_unit=parcel.area_unit.value,
        updated_by=user_id,
    )
    session.add(reg)
    session.flush()
    return reg


def _apply_registration_fields(
    reg: ParcelRegistration,
    data: ParcelRegistrationInput,
    *,
    parcel: Parcel,
    user_id: str,
) -> None:
    if data.registration_status == LandRegistrationStatus.OFFICIALLY_VERIFIED:
        src = (data.verification_source or reg.verification_source or "").strip()
        vdate = (data.verification_date or reg.verification_date or "").strip()
        if not src or not vdate:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Cannot mark parcel as officially_verified without an authorized "
                    "verification_source and verification_date."
                ),
            )
        if (
            reg.identification_method == LandIdentificationMethod.MAP_POLYGON.value
            and not parcel.is_verified_geometry
        ):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "A user-drawn polygon cannot automatically become an officially verified "
                    "land boundary. Import an official survey boundary first."
                ),
            )

    scalar_fields = [
        "is_draft",
        "land_description",
        "country",
        "state",
        "district",
        "mandal_taluk",
        "village",
        "city",
        "pin_code",
        "centroid_lat",
        "centroid_lon",
        "location_source",
        "location_confidence",
        "survey_number",
        "subdivision_number",
        "manual_dimensions_json",
        "road_access",
        "water_availability",
        "irrigation_source",
        "soil_type",
        "current_land_use",
        "valuation_source",
        "valuation_date",
        "verification_source",
        "verification_date",
        "verification_notes",
    ]
    for field in scalar_fields:
        val = getattr(data, field)
        if val is not None:
            setattr(reg, field, val)

    if "estimated_rate_per_sqm" in data.model_fields_set:
        reg.estimated_rate_per_sqm = data.estimated_rate_per_sqm
        if data.estimated_rate_per_sqm is None:
            reg.valuation_source = ""
            reg.valuation_date = None

    if data.registration_status is not None:
        reg.registration_status = data.registration_status.value
    if data.identification_method is not None:
        reg.identification_method = data.identification_method.value
    if data.preferred_area_unit is not None:
        reg.preferred_area_unit = data.preferred_area_unit.value
    if data.shape_type is not None:
        reg.shape_type = data.shape_type.value
    if data.land_category is not None:
        reg.land_category = data.land_category.value

    reg.updated_by = user_id
    reg.updated_at = utc_now()


def _save_parcel_version(
    session: Session,
    *,
    parcel: Parcel,
    processed_geojson: dict[str, Any],
    projected_geojson: dict[str, Any],
    display_wgs84_geojson: dict[str, Any] | None,
    area_sqm: float,
    perimeter_m: float,
    source_crs: str,
    projected_crs: str,
    validation_status: ValidationStatus,
    validation_details: list[dict[str, Any]],
    notes: str,
    user_id: str,
    site_features: list[dict[str, Any]] | None = None,
    is_immutable: bool = False,
    source_file_id: str | None = None,
    checksum: str | None = None,
) -> ParcelGeometryVersion:
    max_ver = session.exec(
        select(func.coalesce(func.max(ParcelGeometryVersion.version), 0)).where(
            ParcelGeometryVersion.parcel_id == parcel.id
        )
    ).one()
    next_version = int(max_ver) + 1
    computed_checksum = (
        checksum
        or hashlib.sha256(json.dumps(processed_geojson, sort_keys=True).encode("utf-8")).hexdigest()
    )

    geom_ver = ParcelGeometryVersion(
        parcel_id=parcel.id,
        version=next_version,
        is_immutable_source=is_immutable,
        geometry_geojson=processed_geojson,
        projected_geometry_geojson=projected_geojson,
        display_wgs84_geojson=display_wgs84_geojson,
        site_features_json=site_features or [],
        area_sqm=area_sqm,
        perimeter_m=perimeter_m,
        crs=source_crs,
        projected_crs=projected_crs,
        validation_status=validation_status,
        validation_details_json=validation_details,
        source_file_id=source_file_id,
        checksum=computed_checksum,
        notes=notes,
        created_by=user_id,
    )
    session.add(geom_ver)
    parcel.active_version = next_version
    return geom_ver


@router.post(
    "/projects/{project_id}/parcels/manual-shape-preview",
    response_model=ManualShapePreviewResponse,
)
def preview_manual_shape(
    project_id: str,
    payload: ManualShapePreviewRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ManualShapePreviewResponse:
    """Validate manual dimensions (square/rect/triangle/trapezoid/irregular) cleanly."""
    require_project_access(session, project_id, current_user)
    try:
        res = build_manual_shape(
            shape_type=payload.shape_type,
            dimensions=payload.dimensions,
            area_unit=payload.area_unit,
        )
    except ManualShapeError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail={"message": str(exc), "code": exc.code},
        ) from exc

    return ManualShapePreviewResponse(
        shape_type=res.shape_type,
        area_sqm=res.processed.area_sqm,
        perimeter_m=res.processed.perimeter_m,
        edge_lengths_m=res.processed.edge_lengths_m,
        unit_conversions=convert_sqm_to_all_units(res.processed.area_sqm),
        projected_geometry_geojson=res.processed.projected_geojson,
        warnings=res.warnings,
    )


@router.post(
    "/projects/{project_id}/parcels",
    response_model=ParcelRead,
    status_code=status.HTTP_201_CREATED,
)
def create_parcel(
    project_id: str,
    payload: ParcelCreate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ParcelRead:
    """Create a parcel via draft, multi-shape manual dimensions, or upcoming GIS boundary."""
    require_project_access(
        session,
        project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )

    area_sqm = 0.0
    area_value = 0.0
    area_unit = payload.area_unit
    perimeter_m: float | None = None
    projected_crs: str | None = None
    parcel_crs = "UNKNOWN"
    shape_result = None

    if payload.shape_type is not None and payload.manual_dimensions is not None:
        try:
            shape_result = build_manual_shape(
                shape_type=payload.shape_type,
                dimensions=payload.manual_dimensions,
                area_unit=payload.area_unit,
            )
        except ManualShapeError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail={"message": str(exc), "code": exc.code},
            ) from exc
        area_sqm = shape_result.processed.area_sqm
        area_value = area_sqm
        area_unit = AreaUnit.SQ_M
        perimeter_m = shape_result.processed.perimeter_m
        projected_crs = shape_result.processed.projected_crs
        parcel_crs = shape_result.processed.source_crs
    elif payload.length_m is not None and payload.width_m is not None:
        area_sqm = payload.length_m * payload.width_m
        area_value = area_sqm
        area_unit = AreaUnit.SQ_M
        perimeter_m = 2.0 * (payload.length_m + payload.width_m)
        projected_crs = LOCAL_METRIC_CRS
        parcel_crs = payload.crs
    elif payload.area_value is not None:
        area_value = payload.area_value
        area_sqm = convert_area_to_sqm(payload.area_value, payload.area_unit)

    parcel = Parcel(
        project_id=project_id,
        name=payload.name,
        source_status=ParcelSourceStatus.MANUAL_UNVERIFIED,
        area_value=area_value,
        area_unit=area_unit,
        area_sqm=area_sqm,
        perimeter_m=perimeter_m,
        crs=parcel_crs,
        projected_crs=projected_crs,
        survey_date=payload.survey_date,
        source_authority=payload.source_authority,
        stated_accuracy=payload.stated_accuracy or "Manual unverified planning entry",
        is_verified_geometry=False,
        active_version=0,
        created_by=current_user.id,
    )
    session.add(parcel)
    session.flush()

    reg = ParcelRegistration(
        parcel_id=parcel.id,
        project_id=project_id,
        registration_status=LandRegistrationStatus.DRAFT.value,
        is_draft=True,
        identification_method=(
            LandIdentificationMethod.MANUAL_MEASUREMENTS.value
            if (
                shape_result is not None
                or (payload.length_m is not None and payload.width_m is not None)
            )
            else LandIdentificationMethod.MAP_POLYGON.value
        ),
        preferred_area_unit=payload.area_unit.value,
        shape_type=(payload.shape_type or LandShapeType.RECTANGLE).value
        if (shape_result is not None or payload.length_m is not None)
        else LandShapeType.POLYGON.value,
        manual_dimensions_json=payload.manual_dimensions
        or (
            {"length_m": payload.length_m, "width_m": payload.width_m}
            if payload.length_m is not None and payload.width_m is not None
            else {}
        ),
        updated_by=current_user.id,
    )
    if payload.registration is not None:
        _apply_registration_fields(
            reg, payload.registration, parcel=parcel, user_id=current_user.id
        )
    session.add(reg)
    session.flush()

    if shape_result is not None:
        checks = list(shape_result.processed.validation_details)
        checks.append(
            {
                "check": "source_verification",
                "status": "review_required",
                "message": (
                    f"Generated from manual {payload.shape_type.value} measurements. "
                    "Unverified planning draft; draw boundary or import GeoJSON to verify."
                ),
            }
        )
        _save_parcel_version(
            session,
            parcel=parcel,
            processed_geojson=shape_result.processed.source_geojson,
            projected_geojson=shape_result.processed.projected_geojson,
            display_wgs84_geojson=shape_result.processed.display_wgs84_geojson,
            area_sqm=shape_result.processed.area_sqm,
            perimeter_m=shape_result.processed.perimeter_m,
            source_crs=shape_result.processed.source_crs,
            projected_crs=shape_result.processed.projected_crs,
            validation_status=ValidationStatus.REVIEW_REQUIRED,
            validation_details=checks,
            notes=f"Manual {payload.shape_type.value} dimensions draft",
            user_id=current_user.id,
        )
        reg.submitted_coordinates_json = shape_result.processed.source_geojson
        if reg.registration_status == LandRegistrationStatus.DRAFT.value and not reg.is_draft:
            reg.registration_status = LandRegistrationStatus.USER_SUBMITTED.value
        elif reg.registration_status == LandRegistrationStatus.DRAFT.value:
            reg.registration_status = LandRegistrationStatus.BOUNDARY_SELECTED.value
    elif payload.length_m is not None and payload.width_m is not None:
        rect_geojson = build_synthetic_rectangle_geojson(payload.length_m, payload.width_m)
        processed = process_parcel_geojson(rect_geojson, crs_override=LOCAL_METRIC_CRS)
        _save_parcel_version(
            session,
            parcel=parcel,
            processed_geojson=processed.source_geojson,
            projected_geojson=processed.projected_geojson,
            display_wgs84_geojson=None,
            area_sqm=processed.area_sqm,
            perimeter_m=processed.perimeter_m,
            source_crs=LOCAL_METRIC_CRS,
            projected_crs=LOCAL_METRIC_CRS,
            validation_status=ValidationStatus.REVIEW_REQUIRED,
            validation_details=[
                {
                    "check": "source_verification",
                    "status": "review_required",
                    "message": (
                        "Generated from manually entered rectangular dimensions "
                        f"({payload.length_m} m x {payload.width_m} m). "
                        "Unverified; import surveyed GeoJSON before final subdivision."
                    ),
                }
            ],
            notes="Manual unverified rectangular dimensions preview",
            user_id=current_user.id,
        )

    record_audit_event(
        session,
        project_id=project_id,
        actor_id=current_user.id,
        event_type="parcel.created",
        object_type="parcel",
        object_id=parcel.id,
        after={
            "name": parcel.name,
            "source_status": parcel.source_status.value,
            "area_sqm": parcel.area_sqm,
            "is_verified_geometry": parcel.is_verified_geometry,
            "registration_status": reg.registration_status,
        },
    )

    session.commit()
    session.refresh(parcel)
    session.refresh(reg)
    return _parcel_to_read(parcel, reg)


@router.get("/projects/{project_id}/parcels", response_model=list[ParcelRead])
def list_parcels(
    project_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[ParcelRead]:
    """List all parcels in a project with linked registration profiles."""
    require_project_access(session, project_id, current_user)
    parcels = session.exec(
        select(Parcel).where(Parcel.project_id == project_id).order_by(Parcel.created_at.asc())
    ).all()
    parcel_ids = [p.id for p in parcels]
    regs_by_parcel: dict[str, ParcelRegistration] = {}
    if parcel_ids:
        regs = session.exec(
            select(ParcelRegistration).where(ParcelRegistration.parcel_id.in_(parcel_ids))
        ).all()
        regs_by_parcel = {r.parcel_id: r for r in regs}
    return [_parcel_to_read(p, regs_by_parcel.get(p.id)) for p in parcels]


@router.patch("/parcels/{parcel_id}/registration", response_model=ParcelGeometryResponse)
def update_parcel_registration(
    parcel_id: str,
    payload: ParcelRegistrationInput,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ParcelGeometryResponse:
    """Update land registration hierarchy, survey ref, land category, or draft/submit state."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")
    require_project_access(
        session,
        parcel.project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )

    reg = _get_or_create_registration(session, parcel=parcel, user_id=current_user.id)
    before = {
        "registration_status": reg.registration_status,
        "village": reg.village,
        "survey_number": reg.survey_number,
        "is_draft": reg.is_draft,
    }
    _apply_registration_fields(reg, payload, parcel=parcel, user_id=current_user.id)
    parcel.updated_at = utc_now()
    session.add(reg)
    session.add(parcel)

    record_audit_event(
        session,
        project_id=parcel.project_id,
        actor_id=current_user.id,
        event_type="parcel.registration_updated",
        object_type="parcel_registration",
        object_id=reg.id,
        before=before,
        after={
            "registration_status": reg.registration_status,
            "village": reg.village,
            "survey_number": reg.survey_number,
            "is_draft": reg.is_draft,
        },
    )
    session.commit()
    return get_parcel_geometry(
        parcel_id=parcel.id,
        version=None,
        include_versions=True,
        current_user=current_user,
        session=session,
    )


@router.post("/parcels/{parcel_id}/boundary-draft", response_model=ParcelGeometryResponse)
def save_map_boundary_draft(
    parcel_id: str,
    payload: ParcelBoundaryDraftRequest,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ParcelGeometryResponse:
    """Save a user-drawn map boundary (and optional map features) into working geometry."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")

    require_project_access(
        session,
        parcel.project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )

    existing_immutable = session.exec(
        select(ParcelGeometryVersion).where(
            ParcelGeometryVersion.parcel_id == parcel.id,
            ParcelGeometryVersion.is_immutable_source.is_(True),
        )
    ).first()
    if existing_immutable is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "An immutable surveyed GeoJSON source already exists for this parcel. "
                "Create a new parcel to draw a new boundary."
            ),
        )

    try:
        processed = process_parcel_geojson(payload.geojson, crs_override=payload.crs)
    except GeometryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    processed_features: list[dict[str, Any]] = []
    feature_warnings: list[dict[str, Any]] = []
    if payload.site_features is not None:
        try:
            processed_features, feature_warnings = validate_and_measure_site_features(
                parcel_projected_geojson=processed.projected_geojson,
                parcel_source_crs=processed.source_crs,
                parcel_projected_crs=processed.projected_crs,
                features=[f.model_dump() for f in payload.site_features],
            )
        except GeometryValidationError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc

    checks = [
        *processed.validation_details,
        *feature_warnings,
        {
            "check": "map_derived_disclaimer",
            "status": "review_required",
            "message": (
                "User-drawn map boundary — segment lengths and area are map-derived "
                "approximations, not an official cadastral survey."
            ),
        },
    ]

    _save_parcel_version(
        session,
        parcel=parcel,
        processed_geojson=processed.source_geojson,
        projected_geojson=processed.projected_geojson,
        display_wgs84_geojson=processed.display_wgs84_geojson,
        area_sqm=processed.area_sqm,
        perimeter_m=processed.perimeter_m,
        source_crs=processed.source_crs,
        projected_crs=processed.projected_crs,
        validation_status=ValidationStatus.REVIEW_REQUIRED,
        validation_details=checks,
        notes=payload.notes.strip() or "User-drawn map boundary draft",
        user_id=current_user.id,
        site_features=processed_features,
        is_immutable=False,
    )

    parcel.source_status = ParcelSourceStatus.SKETCH_UNVERIFIED
    parcel.area_value = processed.area_sqm
    parcel.area_unit = AreaUnit.SQ_M
    parcel.area_sqm = processed.area_sqm
    parcel.perimeter_m = processed.perimeter_m
    parcel.crs = processed.source_crs
    parcel.projected_crs = processed.projected_crs
    parcel.stated_accuracy = "Map-derived boundary drawing (unverified)"
    parcel.is_verified_geometry = False
    parcel.survey_verification_status = SurveyVerificationStatus.PENDING
    parcel.updated_at = utc_now()
    session.add(parcel)

    reg = _get_or_create_registration(session, parcel=parcel, user_id=current_user.id)
    reg.identification_method = LandIdentificationMethod.MAP_POLYGON.value
    reg.submitted_coordinates_json = payload.geojson
    reg.is_draft = not payload.submit_registration
    if reg.registration_status != LandRegistrationStatus.OFFICIALLY_VERIFIED.value:
        reg.registration_status = (
            LandRegistrationStatus.USER_SUBMITTED.value
            if payload.submit_registration
            else LandRegistrationStatus.BOUNDARY_SELECTED.value
        )
    if processed.display_wgs84_geojson:
        wgs_shape = shape(processed.display_wgs84_geojson["geometry"])
        reg.centroid_lon = float(wgs_shape.centroid.x)
        reg.centroid_lat = float(wgs_shape.centroid.y)
    reg.updated_by = current_user.id
    reg.updated_at = utc_now()
    session.add(reg)

    record_audit_event(
        session,
        project_id=parcel.project_id,
        actor_id=current_user.id,
        event_type="parcel.boundary_draft_saved",
        object_type="parcel",
        object_id=parcel.id,
        after={
            "active_version": parcel.active_version,
            "area_sqm": processed.area_sqm,
            "perimeter_m": processed.perimeter_m,
            "site_feature_count": len(processed_features),
            "submitted": payload.submit_registration,
        },
    )
    session.commit()
    return get_parcel_geometry(
        parcel_id=parcel.id,
        version=None,
        include_versions=True,
        current_user=current_user,
        session=session,
    )


@router.post("/parcels/{parcel_id}/imports", response_model=ParcelGeometryResponse)
async def import_parcel_geojson(
    parcel_id: str,
    file: UploadFile = File(...),
    crs: str = Form(default="AUTO"),
    survey_date: str | None = Form(default=None),
    source_authority: str | None = Form(default=None),
    units: str = Form(default="metre"),
    stated_accuracy: str | None = Form(default=None),
    notes: str = Form(default="Imported source boundary"),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ParcelGeometryResponse:
    """Import GeoJSON boundary file, preserve immutable source version, and compute CRS metrics."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")

    require_project_access(
        session,
        parcel.project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )

    existing_immutable = session.exec(
        select(ParcelGeometryVersion).where(
            ParcelGeometryVersion.parcel_id == parcel.id,
            ParcelGeometryVersion.is_immutable_source.is_(True),
        )
    ).first()
    if existing_immutable is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "An immutable surveyed boundary already exists for this parcel. "
                "Create a new parcel to import a different survey boundary."
            ),
        )

    raw_bytes = await file.read()
    try:
        raw_text = raw_bytes.decode("utf-8")
        raw_geojson: dict[str, Any] = json.loads(raw_text)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Malformed GeoJSON file: {exc}",
        ) from exc

    try:
        processed = process_parcel_geojson(raw_geojson, crs_override=crs)
    except GeometryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc

    storage_key, checksum, size_bytes = save_survey_bytes(
        project_id=parcel.project_id,
        original_filename=file.filename or "parcel.geojson",
        content=raw_bytes,
    )

    survey_doc = SurveyDocument(
        project_id=parcel.project_id,
        parcel_id=parcel.id,
        storage_key=storage_key,
        original_filename=file.filename or "parcel.geojson",
        file_type="geojson",
        file_size_bytes=size_bytes,
        checksum=checksum,
        source=source_authority,
        survey_date=survey_date,
        crs=processed.source_crs,
        units=units,
        stated_accuracy=stated_accuracy,
        metadata_json={"projected_crs": processed.projected_crs},
        uploaded_by=current_user.id,
    )
    session.add(survey_doc)
    session.flush()

    geom_ver = _save_parcel_version(
        session,
        parcel=parcel,
        processed_geojson=processed.source_geojson,
        projected_geojson=processed.projected_geojson,
        display_wgs84_geojson=processed.display_wgs84_geojson,
        area_sqm=processed.area_sqm,
        perimeter_m=processed.perimeter_m,
        source_crs=processed.source_crs,
        projected_crs=processed.projected_crs,
        validation_status=processed.validation_status,
        validation_details=processed.validation_details,
        notes=notes.strip() or "Immutable surveyed boundary import",
        user_id=current_user.id,
        is_immutable=True,
        source_file_id=survey_doc.id,
        checksum=checksum,
    )

    parcel.source_status = ParcelSourceStatus.SURVEYED_GEOJSON
    parcel.area_value = processed.area_sqm
    parcel.area_unit = AreaUnit.SQ_M
    parcel.area_sqm = processed.area_sqm
    parcel.perimeter_m = processed.perimeter_m
    parcel.crs = processed.source_crs
    parcel.projected_crs = processed.projected_crs
    parcel.survey_date = survey_date or parcel.survey_date
    parcel.source_authority = source_authority or parcel.source_authority
    parcel.stated_accuracy = stated_accuracy or parcel.stated_accuracy
    parcel.is_verified_geometry = True
    previous_sv_status = parcel.survey_verification_status.value
    parcel.survey_verification_status = SurveyVerificationStatus.UNDER_REVIEW
    parcel.updated_at = utc_now()
    session.add(parcel)

    _, membership = require_project_access(
        session,
        parcel.project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )
    session.add(
        SurveyVerificationRecord(
            parcel_id=parcel.id,
            project_id=parcel.project_id,
            from_status=previous_sv_status,
            to_status=SurveyVerificationStatus.UNDER_REVIEW.value,
            decision_by=current_user.id,
            reviewer_role=membership.role.value,
            source_authority=parcel.source_authority,
            survey_date=parcel.survey_date,
            evidence_document_id=survey_doc.id,
            notes="Survey file uploaded; awaiting authorized surveyor or project owner sign-off.",
        )
    )

    reg = _get_or_create_registration(session, parcel=parcel, user_id=current_user.id)
    reg.identification_method = LandIdentificationMethod.SURVEY_GEOJSON.value
    reg.submitted_coordinates_json = raw_geojson
    if reg.registration_status != LandRegistrationStatus.OFFICIALLY_VERIFIED.value:
        reg.registration_status = LandRegistrationStatus.DOCUMENTS_UPLOADED.value
    if processed.display_wgs84_geojson:
        wgs_shape = shape(processed.display_wgs84_geojson["geometry"])
        reg.centroid_lon = float(wgs_shape.centroid.x)
        reg.centroid_lat = float(wgs_shape.centroid.y)
    reg.updated_by = current_user.id
    reg.updated_at = utc_now()
    session.add(reg)

    record_audit_event(
        session,
        project_id=parcel.project_id,
        actor_id=current_user.id,
        event_type="parcel.geojson_imported",
        object_type="parcel",
        object_id=parcel.id,
        after={
            "version": geom_ver.version,
            "source_crs": processed.source_crs,
            "projected_crs": processed.projected_crs,
            "area_sqm": processed.area_sqm,
            "perimeter_m": processed.perimeter_m,
            "checksum": checksum,
        },
    )

    session.commit()
    return get_parcel_geometry(
        parcel_id=parcel.id,
        version=None,
        include_versions=True,
        current_user=current_user,
        session=session,
    )


@router.get("/parcels/{parcel_id}/geometry", response_model=ParcelGeometryResponse)
def get_parcel_geometry(
    parcel_id: str,
    version: int | None = Query(default=None),
    include_versions: bool = Query(default=True),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ParcelGeometryResponse:
    """Return active/requested parcel geometry, metrics, registration, and attachments."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")

    require_project_access(session, parcel.project_id, current_user)

    target_ver_num = version if version is not None else parcel.active_version
    active_ver: ParcelGeometryVersion | None = None
    if target_ver_num > 0:
        active_ver = session.exec(
            select(ParcelGeometryVersion).where(
                ParcelGeometryVersion.parcel_id == parcel.id,
                ParcelGeometryVersion.version == target_ver_num,
            )
        ).first()
        if version is not None and active_ver is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Parcel geometry version {version} not found.",
            )

    versions: list[ParcelGeometryVersion] = []
    if include_versions:
        versions = list(
            session.exec(
                select(ParcelGeometryVersion)
                .where(ParcelGeometryVersion.parcel_id == parcel.id)
                .order_by(ParcelGeometryVersion.version.desc())
            ).all()
        )

    source_doc: SurveyDocument | None = None
    if active_ver and active_ver.source_file_id:
        source_doc = session.get(SurveyDocument, active_ver.source_file_id)
    else:
        source_doc = session.exec(
            select(SurveyDocument)
            .where(SurveyDocument.parcel_id == parcel.id)
            .order_by(SurveyDocument.created_at.desc())
        ).first()

    reg = session.exec(
        select(ParcelRegistration).where(ParcelRegistration.parcel_id == parcel.id)
    ).first()
    attachments = list(
        session.exec(
            select(ParcelAttachment)
            .where(ParcelAttachment.parcel_id == parcel.id)
            .order_by(ParcelAttachment.created_at.desc())
        ).all()
    )
    sv_records = list(
        session.exec(
            select(SurveyVerificationRecord)
            .where(SurveyVerificationRecord.parcel_id == parcel.id)
            .order_by(SurveyVerificationRecord.created_at.desc())
        ).all()
    )
    reviewer_ids = {r.decision_by for r in sv_records}
    reviewer_names: dict[str, str] = {}
    if reviewer_ids:
        for u in session.exec(select(User).where(User.id.in_(reviewer_ids))).all():
            reviewer_names[u.id] = u.display_name

    return ParcelGeometryResponse(
        parcel=_parcel_to_read(parcel, reg),
        active_geometry=_version_to_read(active_ver) if active_ver else None,
        source_document=_doc_to_read(source_doc) if source_doc else None,
        registration=_reg_to_read(reg),
        attachments=[_attachment_to_read(a) for a in attachments],
        verification_history=[
            SurveyVerificationRecordRead(
                id=rec.id,
                parcel_id=rec.parcel_id,
                project_id=rec.project_id,
                from_status=SurveyVerificationStatus(rec.from_status),
                to_status=SurveyVerificationStatus(rec.to_status),
                decision_by=rec.decision_by,
                reviewer_name=reviewer_names.get(rec.decision_by),
                reviewer_role=rec.reviewer_role,
                source_authority=rec.source_authority,
                survey_date=rec.survey_date,
                evidence_document_id=rec.evidence_document_id,
                notes=rec.notes,
                review_scope_note=rec.review_scope_note,
                created_at=rec.created_at,
            )
            for rec in sv_records
        ],
        versions=[_version_to_read(v) for v in versions],
    )


@router.post("/parcels/{parcel_id}/survey-verification", response_model=ParcelGeometryResponse)
def update_parcel_survey_verification(
    parcel_id: str,
    payload: SurveyVerificationDecisionInput,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ParcelGeometryResponse:
    """Formal surveyor/owner workflow decision on survey documents (never certifies legal title)."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")

    _, membership = require_project_access(
        session,
        parcel.project_id,
        current_user,
        allowed_roles={ProjectRole.PROJECT_OWNER, ProjectRole.SURVEYOR},
    )

    if payload.evidence_document_id:
        ev_doc = session.get(SurveyDocument, payload.evidence_document_id)
        if ev_doc is None or ev_doc.parcel_id != parcel.id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Referenced survey evidence document was not found on this parcel.",
            )

    prev_status = parcel.survey_verification_status
    next_status = payload.status
    eff_authority = (payload.source_authority or parcel.source_authority or "").strip() or None
    eff_date = (payload.survey_date or parcel.survey_date or "").strip() or None

    if next_status == SurveyVerificationStatus.VERIFIED:
        if parcel.active_version < 1:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="Add or import parcel geometry before marking a survey verified.",
            )
        if not eff_authority or not eff_date:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "Survey authority and survey date are required before marking "
                    "survey_verification_status as verified."
                ),
            )
        has_survey_doc = (
            session.exec(
                select(SurveyDocument).where(SurveyDocument.parcel_id == parcel.id)
            ).first()
            is not None
        )
        has_attachment = (
            session.exec(
                select(ParcelAttachment).where(ParcelAttachment.parcel_id == parcel.id)
            ).first()
            is not None
        )
        if not (parcel.is_verified_geometry or has_survey_doc or has_attachment):
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=(
                    "A user-drawn boundary or manual entry without uploaded survey GeoJSON or "
                    "supporting survey evidence cannot be marked verified."
                ),
            )

    if next_status == SurveyVerificationStatus.REJECTED and not payload.notes.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Rejection notes explaining what must be corrected are required.",
        )

    parcel.survey_verification_status = next_status
    if eff_authority:
        parcel.source_authority = eff_authority
    if eff_date:
        parcel.survey_date = eff_date

    reg = _get_or_create_registration(session, parcel=parcel, user_id=current_user.id)
    if next_status == SurveyVerificationStatus.VERIFIED:
        parcel.is_verified_geometry = True
        reg.verification_source = eff_authority
        reg.verification_date = eff_date
        reg.verification_notes = payload.notes.strip() or (
            "Survey document verification completed by authorized reviewer "
            "(does not certify legal title)."
        )
        reg.registration_status = LandRegistrationStatus.OFFICIALLY_VERIFIED.value
    elif next_status == SurveyVerificationStatus.REJECTED:
        parcel.is_verified_geometry = False
        reg.verification_notes = payload.notes.strip()
        if reg.registration_status == LandRegistrationStatus.OFFICIALLY_VERIFIED.value:
            reg.registration_status = LandRegistrationStatus.PENDING_VERIFICATION.value
    elif next_status == SurveyVerificationStatus.UNDER_REVIEW:
        if reg.registration_status != LandRegistrationStatus.OFFICIALLY_VERIFIED.value:
            reg.registration_status = LandRegistrationStatus.PENDING_VERIFICATION.value

    parcel.updated_at = utc_now()
    reg.updated_by = current_user.id
    reg.updated_at = utc_now()
    session.add(parcel)
    session.add(reg)

    review_scope_note = (
        "Survey document verification confirms submitted survey evidence & review decision only; "
        "it does NOT establish or certify legal land title or ownership."
    )
    record = SurveyVerificationRecord(
        parcel_id=parcel.id,
        project_id=parcel.project_id,
        from_status=prev_status.value,
        to_status=next_status.value,
        decision_by=current_user.id,
        reviewer_role=membership.role.value,
        source_authority=eff_authority,
        survey_date=eff_date,
        evidence_document_id=payload.evidence_document_id,
        notes=payload.notes.strip(),
        review_scope_note=review_scope_note,
    )
    session.add(record)
    session.flush()

    record_audit_event(
        session,
        project_id=parcel.project_id,
        actor_id=current_user.id,
        event_type="parcel.survey_verification_updated",
        object_type="parcel",
        object_id=parcel.id,
        before={"survey_verification_status": prev_status.value},
        after={
            "survey_verification_status": next_status.value,
            "source_authority": eff_authority,
            "survey_date": eff_date,
            "notes": payload.notes.strip(),
            "review_scope_note": review_scope_note,
        },
    )
    session.commit()
    return get_parcel_geometry(
        parcel_id=parcel.id,
        version=None,
        include_versions=True,
        current_user=current_user,
        session=session,
    )


@router.post("/parcels/{parcel_id}/site-features", response_model=ParcelGeometryResponse)
def update_parcel_site_features(
    parcel_id: str,
    payload: SiteFeaturesUpdate,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ParcelGeometryResponse:
    """Create a working geometry version with marked site features (source stays immutable)."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")

    require_project_access(
        session,
        parcel.project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )

    if parcel.active_version < 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Draw on the map, import GeoJSON, or enter shape dimensions "
                "before marking features."
            ),
        )

    base_ver = session.exec(
        select(ParcelGeometryVersion).where(
            ParcelGeometryVersion.parcel_id == parcel.id,
            ParcelGeometryVersion.version == parcel.active_version,
        )
    ).first()
    if base_ver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Active parcel geometry not found."
        )

    try:
        processed_features, feature_warnings = validate_and_measure_site_features(
            parcel_projected_geojson=base_ver.projected_geometry_geojson,
            parcel_source_crs=base_ver.crs,
            parcel_projected_crs=base_ver.projected_crs,
            features=[f.model_dump() for f in payload.features],
        )
    except GeometryValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    base_checks = [
        c for c in base_ver.validation_details_json if c.get("check") != "site_feature_boundary"
    ]
    combined_checks = [*base_checks, *feature_warnings]
    next_status = (
        ValidationStatus.REVIEW_REQUIRED
        if any(c.get("status") == "review_required" for c in combined_checks)
        else ValidationStatus.VALID
    )

    new_ver = _save_parcel_version(
        session,
        parcel=parcel,
        processed_geojson=base_ver.geometry_geojson,
        projected_geojson=base_ver.projected_geometry_geojson,
        display_wgs84_geojson=base_ver.display_wgs84_geojson,
        area_sqm=base_ver.area_sqm,
        perimeter_m=base_ver.perimeter_m,
        source_crs=base_ver.crs,
        projected_crs=base_ver.projected_crs,
        validation_status=next_status,
        validation_details=combined_checks,
        notes=payload.notes,
        user_id=current_user.id,
        site_features=processed_features,
        is_immutable=False,
        source_file_id=base_ver.source_file_id,
        checksum=base_ver.checksum,
    )
    parcel.updated_at = utc_now()
    session.add(parcel)

    record_audit_event(
        session,
        project_id=parcel.project_id,
        actor_id=current_user.id,
        event_type="parcel.site_features_updated",
        object_type="parcel_geometry_version",
        object_id=new_ver.id,
        after={
            "parcel_id": parcel.id,
            "version": new_ver.version,
            "feature_count": len(processed_features),
        },
    )

    session.commit()
    return get_parcel_geometry(
        parcel_id=parcel.id,
        version=None,
        include_versions=True,
        current_user=current_user,
        session=session,
    )


@router.post(
    "/parcels/{parcel_id}/attachments",
    response_model=ParcelAttachmentRead,
    status_code=status.HTTP_201_CREATED,
)
async def upload_parcel_attachment(
    parcel_id: str,
    file: UploadFile = File(...),
    category: str = Form(default="supporting_doc"),
    notes: str = Form(default=""),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> ParcelAttachmentRead:
    """Upload private supporting parcel photograph, FMB sketch, or PDF land document."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")
    require_project_access(
        session,
        parcel.project_id,
        current_user,
        allowed_roles=TECHNICAL_EDITOR_ROLES,
    )

    raw_bytes = await file.read()
    storage_key, checksum, size_bytes, content_type = save_parcel_attachment_bytes(
        project_id=parcel.project_id,
        original_filename=file.filename or "document.pdf",
        content=raw_bytes,
    )
    att = ParcelAttachment(
        project_id=parcel.project_id,
        parcel_id=parcel.id,
        category=category.strip() or "supporting_doc",
        storage_key=storage_key,
        original_filename=file.filename or "document.pdf",
        content_type=content_type,
        file_size_bytes=size_bytes,
        checksum=checksum,
        notes=notes.strip(),
        uploaded_by=current_user.id,
    )
    session.add(att)

    reg = _get_or_create_registration(session, parcel=parcel, user_id=current_user.id)
    if reg.registration_status in {
        LandRegistrationStatus.DRAFT.value,
        LandRegistrationStatus.LOCATION_DETECTED.value,
        LandRegistrationStatus.BOUNDARY_SELECTED.value,
    }:
        reg.registration_status = LandRegistrationStatus.DOCUMENTS_UPLOADED.value
    reg.updated_by = current_user.id
    reg.updated_at = utc_now()
    session.add(reg)

    record_audit_event(
        session,
        project_id=parcel.project_id,
        actor_id=current_user.id,
        event_type="parcel.attachment_uploaded",
        object_type="parcel_attachment",
        object_id=att.id,
        after={"filename": att.original_filename, "category": att.category, "checksum": checksum},
    )
    session.commit()
    session.refresh(att)
    return _attachment_to_read(att)


@router.get("/parcels/{parcel_id}/attachments", response_model=list[ParcelAttachmentRead])
def list_parcel_attachments(
    parcel_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> list[ParcelAttachmentRead]:
    """List uploaded photos and supporting documents for a parcel."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")
    require_project_access(session, parcel.project_id, current_user)
    rows = session.exec(
        select(ParcelAttachment)
        .where(ParcelAttachment.parcel_id == parcel.id)
        .order_by(ParcelAttachment.created_at.desc())
    ).all()
    return [_attachment_to_read(r) for r in rows]


@router.get("/parcel-attachments/{attachment_id}/link", response_model=DownloadLinkResponse)
def get_attachment_download_link(
    attachment_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> DownloadLinkResponse:
    """Issue short-lived download token for a parcel attachment."""
    att = session.get(ParcelAttachment, attachment_id)
    if att is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")
    require_project_access(session, att.project_id, current_user)
    token = create_short_lived_download_token(
        doc_id=att.id, user_id=current_user.id, expires_seconds=300
    )
    return DownloadLinkResponse(
        doc_id=att.id,
        expires_in_seconds=300,
        download_url=f"/parcel-attachments/download?token={token}",
    )


@router.get("/parcel-attachments/download")
def download_attachment_via_token(
    token: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Download parcel attachment using short-lived signed token + active RBAC."""
    att_id, token_uid = verify_short_lived_download_token(token)
    if token_uid != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Download link belongs to a different user.",
        )
    return download_parcel_attachment(
        attachment_id=att_id, current_user=current_user, session=session
    )


@router.get("/parcel-attachments/{attachment_id}")
def download_parcel_attachment(
    attachment_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Download private parcel photo or supporting document cleanly after RBAC check."""
    att = session.get(ParcelAttachment, attachment_id)
    if att is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Attachment not found.")
    require_project_access(session, att.project_id, current_user)
    raw = read_private_bytes(att.storage_key)
    return Response(
        content=raw,
        media_type=att.content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{att.original_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/parcels/{parcel_id}/export/geojson")
def export_parcel_geojson(
    parcel_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Download GeoJSON FeatureCollection with boundary, location features, and provenance."""
    detail = get_parcel_geometry(
        parcel_id=parcel_id,
        version=None,
        include_versions=False,
        current_user=current_user,
        session=session,
    )
    features: list[dict[str, Any]] = []
    if detail.active_geometry:
        base_feat = (
            detail.active_geometry.display_wgs84_geojson
            or detail.active_geometry.projected_geometry_geojson
        )
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "kind": "parcel_boundary",
                    "parcel_id": detail.parcel.id,
                    "name": detail.parcel.name,
                    "source_status": detail.parcel.source_status.value,
                    "is_verified_geometry": detail.parcel.is_verified_geometry,
                    "crs": detail.parcel.crs,
                    "projected_crs": detail.parcel.projected_crs,
                    "area_sqm": detail.active_geometry.area_sqm,
                    "perimeter_m": detail.active_geometry.perimeter_m,
                    "edge_lengths_m": detail.active_geometry.edge_lengths_m,
                    "unit_conversions": detail.parcel.unit_conversions,
                    "registration": detail.registration.model_dump()
                    if detail.registration
                    else None,
                    "disclaimer": (
                        "Unverified user-submitted boundaries are not official cadastral surveys."
                    ),
                },
                "geometry": base_feat["geometry"],
            }
        )
        for sf in detail.active_geometry.site_features_json:
            geom = sf.get("display_wgs84_geometry") or sf.get("projected_geometry")
            if geom:
                features.append(
                    {
                        "type": "Feature",
                        "properties": {
                            "kind": "land_feature",
                            "feature_type": sf.get("feature_type"),
                            "label": sf.get("label"),
                            "notes": sf.get("notes"),
                            "area_sqm": sf.get("area_sqm"),
                            "length_m": sf.get("length_m"),
                            "inside_parcel": sf.get("inside_parcel"),
                        },
                        "geometry": geom,
                    }
                )

    fc = {
        "type": "FeatureCollection",
        "properties": {
            "parcel_id": detail.parcel.id,
            "name": detail.parcel.name,
            "exported_at": utc_now().isoformat(),
        },
        "features": features,
    }
    raw = json.dumps(fc, indent=2, default=str).encode("utf-8")
    safe_name = detail.parcel.name.lower().replace(" ", "_")[:60] or "parcel"
    return Response(
        content=raw,
        media_type="application/geo+json",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}_boundary.geojson"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/parcels/{parcel_id}/export/summary-pdf")
def export_parcel_summary_pdf(
    parcel_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Generate and stream a PDF Land Registration Summary report for a parcel."""
    parcel = session.get(Parcel, parcel_id)
    if parcel is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Parcel not found.")
    require_project_access(session, parcel.project_id, current_user)
    project = session.get(Project, parcel.project_id)
    assert project is not None

    active_ver = (
        session.exec(
            select(ParcelGeometryVersion).where(
                ParcelGeometryVersion.parcel_id == parcel.id,
                ParcelGeometryVersion.version == parcel.active_version,
            )
        ).first()
        if parcel.active_version > 0
        else None
    )
    reg = session.exec(
        select(ParcelRegistration).where(ParcelRegistration.parcel_id == parcel.id)
    ).first()

    edge_lengths = _version_to_read(active_ver).edge_lengths_m if active_ver else []
    pdf_bytes = generate_parcel_summary_pdf_bytes(
        project=project,
        parcel=parcel,
        geometry_version=active_ver,
        registration=reg,
        edge_lengths_m=edge_lengths,
    )
    safe_name = parcel.name.lower().replace(" ", "_")[:60] or "parcel"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe_name}_land_summary.pdf"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/survey-documents/download")
def download_survey_via_token(
    token: str = Query(...),
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Download a survey document using a short-lived signed token plus active project RBAC."""
    doc_id, token_uid = verify_short_lived_download_token(token)
    if token_uid != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Download link belongs to a different user.",
        )
    return download_survey_document(doc_id=doc_id, current_user=current_user, session=session)


@router.get("/survey-documents/{doc_id}/link", response_model=DownloadLinkResponse)
def get_survey_download_link(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> DownloadLinkResponse:
    """Generate a short-lived (5-minute) download URL for an authorized project member."""
    doc = session.get(SurveyDocument, doc_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Survey document not found."
        )

    require_project_access(session, doc.project_id, current_user)
    token = create_short_lived_download_token(
        doc_id=doc.id, user_id=current_user.id, expires_seconds=300
    )
    return DownloadLinkResponse(
        doc_id=doc.id,
        expires_in_seconds=300,
        download_url=f"/survey-documents/download?token={token}",
    )


@router.get("/survey-documents/{doc_id}")
def download_survey_document(
    doc_id: str,
    current_user: User = Depends(get_current_user),
    session: Session = Depends(get_session),
) -> Response:
    """Serve private uploaded survey file only to authorized project members."""
    doc = session.get(SurveyDocument, doc_id)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Survey document not found."
        )

    require_project_access(session, doc.project_id, current_user)
    raw = read_survey_bytes(doc.storage_key)
    return Response(
        content=raw,
        media_type="application/geo+json",
        headers={
            "Content-Disposition": f'attachment; filename="{doc.original_filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
