"""Deterministic PDF planning report and DXF CAD export generators."""

from __future__ import annotations

import io
from datetime import UTC, datetime
from typing import Any

import ezdxf
from fpdf import FPDF
from shapely.geometry import MultiPolygon, Polygon, shape
from shapely.geometry.base import BaseGeometry

from app.models.parcel import Parcel, ParcelGeometryVersion, ParcelRegistration
from app.models.project import Project
from app.schemas.collaboration import ApprovalRead, CommentRead, VoteTallyRead
from app.schemas.layout import LayoutDetailRead
from app.services.units import convert_sqm_to_all_units

PLOT_RGB_PALETTE = [
    (56, 189, 248),
    (52, 211, 153),
    (251, 191, 36),
    (167, 139, 250),
    (251, 113, 133),
    (45, 212, 191),
    (249, 115, 22),
    (96, 165, 250),
]


def _pdf_safe(text: object) -> str:
    """Normalize Unicode punctuation so core Helvetica PDF fonts render reliably."""
    raw = str(text or "")
    replacements = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2022": "*",
        "\u00b2": "2",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2264": "<=",
        "\u2265": ">=",
    }
    for src, dst in replacements.items():
        raw = raw.replace(src, dst)
    return raw.encode("latin-1", errors="replace").decode("latin-1")


def _extract_rings(geom: BaseGeometry) -> list[list[tuple[float, float]]]:
    polys: list[Polygon] = []
    if isinstance(geom, Polygon):
        polys = [geom]
    elif isinstance(geom, MultiPolygon):
        polys = list(geom.geoms)
    rings: list[list[tuple[float, float]]] = []
    for poly in polys:
        coords = [(float(x), float(y)) for x, y, *_ in poly.exterior.coords]
        if len(coords) >= 3:
            rings.append(coords)
    return rings


def _add_geojson_to_dxf(msp: Any, geojson_obj: dict[str, Any], *, layer: str) -> None:
    geom_dict = geojson_obj.get("geometry") if geojson_obj.get("type") == "Feature" else geojson_obj
    if not geom_dict:
        return
    geom = shape(geom_dict)
    for ring in _extract_rings(geom):
        pts = ring[:-1] if len(ring) > 3 and ring[0] == ring[-1] else ring
        msp.add_lwpolyline(pts, close=True, dxfattribs={"layer": layer})


def build_dxf_bytes(
    *,
    project: Project,
    parcel: Parcel,
    parcel_ver: ParcelGeometryVersion,
    layout_detail: LayoutDetailRead,
) -> bytes:
    """Export projected 2D parcel, plots, roads, shared areas, and metadata into R2010 DXF."""
    doc = ezdxf.new("R2010")
    doc.units = ezdxf.units.M
    layers = doc.layers
    for layer_name, color in [
        ("PARCEL_BOUNDARY", 7),
        ("PLOTS", 3),
        ("ROADS", 8),
        ("SHARED_AREAS", 1),
        ("LABELS", 5),
    ]:
        if layer_name not in layers:
            layers.add(layer_name, color=color)

    msp = doc.modelspace()
    _add_geojson_to_dxf(msp, parcel_ver.projected_geometry_geojson, layer="PARCEL_BOUNDARY")

    for plot in layout_detail.plots:
        _add_geojson_to_dxf(msp, plot.geometry_geojson, layer="PLOTS")
        geom_dict = (
            plot.geometry_geojson.get("geometry")
            if plot.geometry_geojson.get("type") == "Feature"
            else plot.geometry_geojson
        )
        if geom_dict:
            poly = shape(geom_dict)
            c = poly.centroid
            owner_txt = plot.owner_name or "Unassigned"
            label_text = f"{plot.plot_label} | {owner_txt} | {plot.actual_area:,.1f} m2"
            msp.add_mtext(
                label_text,
                dxfattribs={
                    "layer": "LABELS",
                    "char_height": 1.8,
                    "insert": (float(c.x), float(c.y)),
                },
            )

    for road in layout_detail.roads:
        _add_geojson_to_dxf(msp, road.geometry_geojson, layer="ROADS")

    for sa in layout_detail.shared_areas:
        _add_geojson_to_dxf(msp, sa.geometry_geojson, layer="SHARED_AREAS")

    bounds = layout_detail.parcel_bounds_projected or [0.0, 0.0, 100.0, 60.0]
    header_x = float(bounds[0])
    header_y = float(bounds[3]) + 6.0
    exported_at = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    header_block = (
        f"SMART DIVISION PLANNING EXPORT (NOT A CADASTRAL OR CONSTRUCTION DRAWING)\\P"
        f"Project: {project.name} | Parcel: {parcel.name} (src v{parcel.active_version}, "
        f"{parcel.source_status.value})\\P"
        f"Layout: {layout_detail.name} v{layout_detail.version} | Status: "
        f"{layout_detail.status.value}\\P"
        f"CRS: {layout_detail.projected_crs} | Units: meters (m) / sq meters (m2) | "
        f"Exported: {exported_at}"
    )
    msp.add_mtext(
        header_block,
        dxfattribs={
            "layer": "LABELS",
            "char_height": 2.0,
            "insert": (header_x, header_y),
        },
    )

    buf = io.StringIO()
    doc.write(buf)
    return buf.getvalue().encode("utf-8")


def _draw_scaled_plan_on_pdf(pdf: FPDF, layout_detail: LayoutDetailRead) -> None:
    bounds = layout_detail.parcel_bounds_projected
    if len(bounds) != 4:
        return
    minx, miny, maxx, maxy = bounds
    span_x = max(maxx - minx, 1.0)
    span_y = max(maxy - miny, 1.0)

    box_x = 14.0
    box_y = pdf.get_y() + 2.0
    box_w = 182.0
    box_h = 74.0
    pad = 5.0

    pdf.set_draw_color(203, 213, 225)
    pdf.set_fill_color(248, 250, 252)
    pdf.rect(box_x, box_y, box_w, box_h, style="DF")

    scale = min((box_w - 2 * pad) / span_x, (box_h - 2 * pad) / span_y)
    off_x = box_x + (box_w - span_x * scale) / 2.0
    off_y = box_y + (box_h - span_y * scale) / 2.0

    def to_pdf_pt(x: float, y: float) -> tuple[float, float]:
        px = off_x + (x - minx) * scale
        py = box_y + box_h - (off_y - box_y + (y - miny) * scale)
        return (px, py)

    # Outer parcel outline
    p_geom = shape(layout_detail.parcel_geometry_geojson["geometry"])
    pdf.set_draw_color(15, 23, 42)
    pdf.set_line_width(0.6)
    for ring in _extract_rings(p_geom):
        pts = [to_pdf_pt(x, y) for x, y in ring[:-1]]
        if len(pts) >= 3:
            pdf.polygon(pts, style="D")

    # Shared areas
    pdf.set_draw_color(220, 38, 38)
    pdf.set_fill_color(254, 226, 226)
    pdf.set_line_width(0.3)
    for sa in layout_detail.shared_areas:
        sg = shape(sa.geometry_geojson["geometry"])
        for ring in _extract_rings(sg):
            pts = [to_pdf_pt(x, y) for x, y in ring[:-1]]
            if len(pts) >= 3:
                pdf.polygon(pts, style="DF")

    # Roads
    pdf.set_draw_color(71, 85, 105)
    pdf.set_fill_color(203, 213, 225)
    for rd in layout_detail.roads:
        rg = shape(rd.geometry_geojson["geometry"])
        for ring in _extract_rings(rg):
            pts = [to_pdf_pt(x, y) for x, y in ring[:-1]]
            if len(pts) >= 3:
                pdf.polygon(pts, style="DF")

    # Plots + centered labels
    for idx, plot in enumerate(layout_detail.plots):
        r, g, b = PLOT_RGB_PALETTE[idx % len(PLOT_RGB_PALETTE)]
        # Light pastel mix with white for legible print contrast
        pdf.set_fill_color((r + 255) // 2, (g + 255) // 2, (b + 255) // 2)
        pdf.set_draw_color(30, 41, 59)
        pdf.set_line_width(0.35)
        pg = shape(plot.geometry_geojson["geometry"])
        for ring in _extract_rings(pg):
            pts = [to_pdf_pt(x, y) for x, y in ring[:-1]]
            if len(pts) >= 3:
                pdf.polygon(pts, style="DF")
        c = pg.centroid
        cx, cy = to_pdf_pt(float(c.x), float(c.y))
        pdf.set_font("Helvetica", "B", 7)
        pdf.set_text_color(15, 23, 42)
        pdf.set_xy(cx - 16.0, cy - 3.5)
        pdf.cell(32.0, 3.5, _pdf_safe(plot.plot_label), align="C")
        pdf.set_font("Helvetica", "", 6)
        pdf.set_xy(cx - 16.0, cy)
        pdf.cell(32.0, 3.5, _pdf_safe(f"{plot.actual_area:,.0f} m2"), align="C")

    pdf.set_xy(pdf.l_margin, box_y + box_h + 4.0)


class _ReportPDF(FPDF):
    def __init__(self, footer_note: str) -> None:
        super().__init__()
        self._footer_note = _pdf_safe(footer_note)

    def footer(self) -> None:
        self.set_xy(self.l_margin, -13)
        self.set_font("Helvetica", "I", 7)
        self.set_text_color(100, 116, 139)
        self.cell(self.epw, 5, f"{self._footer_note} | Page {self.page_no()}", align="C")


def build_pdf_bytes(
    *,
    project: Project,
    parcel: Parcel,
    parcel_ver: ParcelGeometryVersion,
    layout_detail: LayoutDetailRead,
    scorecard: dict[str, Any],
    comments: list[CommentRead],
    vote_tally: VoteTallyRead,
    approvals: list[ApprovalRead],
) -> bytes:
    """Generate structured planning proposal PDF report with CRS, provenance & disclaimers."""
    disclaimer_short = (
        "Conceptual Planning Proposal Only - Not an Approved Cadastral Survey, "
        "Title Transfer, or Construction Drawing"
    )
    pdf = _ReportPDF(disclaimer_short)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    # Disclaimer Banner
    pdf.set_fill_color(254, 243, 199)
    pdf.set_draw_color(217, 119, 6)
    pdf.set_text_color(146, 64, 14)
    pdf.set_font("Helvetica", "B", 8)
    pdf.multi_cell(
        0,
        5,
        _pdf_safe(
            "NOTICE & LIMITATIONS: " + disclaimer_short.upper() + ". "
            "Qualified surveyors, civil engineers, lawyers, and statutory authorities must "
            "verify legal boundaries, zoning compliance, and final registration."
        ),
        border=1,
        fill=True,
    )
    pdf.ln(3)

    # Project & Layout Header
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(
        0, 8, _pdf_safe(f"Smart Division Proposal: {project.name}"), new_x="LMARGIN", new_y="NEXT"
    )
    pdf.set_font("Helvetica", "", 9.5)
    generated_utc = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    pdf.cell(
        0,
        5,
        _pdf_safe(
            f"Layout: {layout_detail.name} (v{layout_detail.version}) | "
            f"Status: {layout_detail.status.value} | Generated: {generated_utc}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.cell(
        0,
        5,
        _pdf_safe(
            f"Project Location: {project.location or 'Unspecified'} | "
            f"Allocation Mode: {layout_detail.mode.value} | "
            f"Shared Policy: {layout_detail.shared_area_policy.value}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.cell(
        0,
        5,
        _pdf_safe(
            f"CRS & Units: {layout_detail.projected_crs} (meters / m2) | "
            f"Source Boundary: {parcel.name} v{parcel.active_version} "
            f"({parcel.source_status.value}) | Checksum: {parcel_ver.checksum[:12]}..."
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(2)

    # Embedded 2D Scaled Diagram
    _draw_scaled_plan_on_pdf(pdf, layout_detail)

    # Allocation & Fairness Table
    pdf.set_font("Helvetica", "B", 11)
    pdf.set_text_color(15, 23, 42)
    pdf.cell(0, 6, "Plot Allocation & Fairness Summary", new_x="LMARGIN", new_y="NEXT")

    headers = ["Plot", "Owner", "Target m2", "Actual m2", "Frontage m", "Access", "Soft Score"]
    widths = [22, 46, 24, 24, 24, 20, 22]
    pdf.set_fill_color(15, 23, 42)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font("Helvetica", "B", 8)
    for h, w in zip(headers, widths, strict=True):
        pdf.cell(w, 6, h, border=1, fill=True, align="C")
    pdf.ln()

    owner_score_by_plot = {o["plot_id"]: o for o in scorecard.get("owners", [])}
    pdf.set_text_color(15, 23, 42)
    pdf.set_font("Helvetica", "", 8)
    for plot in layout_detail.plots:
        ocard = owner_score_by_plot.get(plot.id, {})
        soft = f"{float(ocard.get('weighted_soft_score', 0.0)):.1f}/100"
        row = [
            plot.plot_label,
            plot.owner_name or "Unassigned",
            f"{plot.target_area:,.1f}",
            f"{plot.actual_area:,.1f}",
            f"{plot.frontage_m:.1f}",
            "Yes" if plot.has_road_access else "Landlocked",
            soft,
        ]
        for val, w in zip(row, widths, strict=True):
            pdf.cell(w, 5.5, _pdf_safe(val)[:26], border=1, align="C")
        pdf.ln()

    pdf.set_font("Helvetica", "I", 8)
    pdf.cell(
        0,
        5,
        _pdf_safe(
            f"Total Plots Area: {layout_detail.total_plots_area_sqm:,.1f} m2 | "
            f"Total Road Reserve: {layout_detail.total_roads_area_sqm:,.1f} m2 | "
            f"Hard Constraints: {scorecard.get('hard_constraint_status', 'unknown')}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    pdf.ln(2)

    # Validation Report
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(
        pdf.epw, 6, "Mandatory Geometry & Rule Validation Results", new_x="LMARGIN", new_y="NEXT"
    )
    pdf.set_font("Helvetica", "", 8)
    for chk in layout_detail.validations:
        msg = chk.details_json.get("message", "")
        line = _pdf_safe(
            f"[{chk.status.value.upper()} / {chk.severity.value}] {chk.check_type}: {msg}"
        )
        pdf.multi_cell(pdf.epw, 4.5, line, new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)

    # Voting & Decision Summary
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(pdf.epw, 6, "Consensus, Comments & Decision Record", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.5)
    pdf.multi_cell(
        pdf.epw,
        4.5,
        _pdf_safe(
            f"Project status: {project.status.value} | "
            f"Consensus: {vote_tally.consensus_status} "
            f"({vote_tally.active_valid_vote_count}/{vote_tally.required_approver_count} "
            f"required approver votes recorded)."
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    for app in approvals:
        pdf.multi_cell(
            pdf.epw,
            4.5,
            _pdf_safe(
                f"Decision Record ({app.notice_version}): {app.approver_display_name} confirmed "
                f"layout v{app.layout_version} on {app.timestamp.strftime('%Y-%m-%d %H:%M UTC')}. "
                f"{app.notice_text}"
            ),
            new_x="LMARGIN",
            new_y="NEXT",
        )
    if comments:
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.cell(
            pdf.epw,
            5,
            f"Recent Discussion Comments ({len(comments)} total):",
            new_x="LMARGIN",
            new_y="NEXT",
        )
        pdf.set_font("Helvetica", "", 8)
        for c in comments[:5]:
            pdf.multi_cell(
                pdf.epw,
                4.5,
                _pdf_safe(f"- {c.author_display_name}: {c.body}"),
                new_x="LMARGIN",
                new_y="NEXT",
            )

    raw_out = pdf.output()
    return (
        bytes(raw_out)
        if isinstance(raw_out, (bytes, bytearray))
        else str(raw_out).encode("latin-1")
    )


def generate_parcel_summary_pdf_bytes(
    *,
    project: Project,
    parcel: Parcel,
    geometry_version: ParcelGeometryVersion | None,
    registration: ParcelRegistration | None,
    edge_lengths_m: list[float],
) -> bytes:
    """Generate a single-parcel Land Registration Summary PDF with map & conversions."""
    pdf = FPDF(orientation="P", unit="mm", format="A4")
    pdf.set_auto_page_break(auto=True, margin=14)
    pdf.add_page()

    pdf.set_font("Helvetica", "B", 15)
    pdf.cell(
        pdf.epw,
        8,
        _pdf_safe(f"Smart Land Registration Summary - {parcel.name}"),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.set_font("Helvetica", "", 8.5)
    reg_status = registration.registration_status if registration else "draft"
    ident_method = registration.identification_method if registration else "manual"
    gen_stamp = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    pdf.multi_cell(
        pdf.epw,
        4.5,
        _pdf_safe(
            f"Project: {project.name} | Registration Status: {reg_status} | "
            f"Input Method: {ident_method} | Generated: {gen_stamp}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )

    pdf.set_fill_color(255, 248, 225)
    pdf.set_font("Helvetica", "B", 8)
    verification_label = (
        f"OFFICIALLY VERIFIED ({registration.verification_source or 'Authorized source'}, "
        f"{registration.verification_date or 'date unspecified'})"
        if registration and registration.registration_status == "officially_verified"
        else "UNVERIFIED / USER-SUBMITTED RECORD - Not a deed or licensed survey."
    )
    pdf.multi_cell(
        pdf.epw, 4.5, _pdf_safe(verification_label), fill=True, new_x="LMARGIN", new_y="NEXT"
    )
    pdf.ln(3)

    # Location & Identification Block
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(pdf.epw, 6, "Location Hierarchy & Land Reference", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 8.5)
    if registration:
        loc_parts = [
            f"Village/City: {registration.village or registration.city or '-'}",
            f"Mandal/Taluk: {registration.mandal_taluk or '-'}",
            f"District: {registration.district or '-'}",
            f"State: {registration.state or '-'}",
            f"Country: {registration.country or '-'}",
            f"PIN: {registration.pin_code or '-'}",
        ]
        pdf.multi_cell(
            pdf.epw, 4.5, _pdf_safe(" | ".join(loc_parts)), new_x="LMARGIN", new_y="NEXT"
        )
        coords_txt = (
            f"{registration.centroid_lat:.6f}, {registration.centroid_lon:.6f}"
            if registration.centroid_lat is not None and registration.centroid_lon is not None
            else "Not set"
        )
        ref_parts = [
            f"Survey No.: {registration.survey_number or '-'}",
            f"Subdivision No.: {registration.subdivision_number or '-'}",
            f"Category: {registration.land_category or '-'}",
            f"Coordinates: {coords_txt}",
        ]
        pdf.multi_cell(
            pdf.epw, 4.5, _pdf_safe(" | ".join(ref_parts)), new_x="LMARGIN", new_y="NEXT"
        )
        if registration.road_access or registration.irrigation_source or registration.soil_type:
            water_val = registration.water_availability or registration.irrigation_source or "-"
            soil_val = registration.soil_type or registration.current_land_use or "-"
            pdf.multi_cell(
                pdf.epw,
                4.5,
                _pdf_safe(
                    f"Road access: {registration.road_access or '-'} | "
                    f"Water/Irrigation: {water_val} | "
                    f"Soil/Use: {soil_val}"
                ),
                new_x="LMARGIN",
                new_y="NEXT",
            )
    else:
        pdf.cell(
            pdf.epw, 5, "No extended registration metadata recorded.", new_x="LMARGIN", new_y="NEXT"
        )
    pdf.ln(2)

    # Measurements & Conversions
    area_sqm = geometry_version.area_sqm if geometry_version else parcel.area_sqm
    perim_m = geometry_version.perimeter_m if geometry_version else (parcel.perimeter_m or 0.0)
    conv = convert_sqm_to_all_units(max(area_sqm, 0.0))
    pdf.set_font("Helvetica", "B", 11)
    pdf.cell(
        pdf.epw, 6, "Measurements & Indian/Metric Unit Conversions", new_x="LMARGIN", new_y="NEXT"
    )
    pdf.set_font("Helvetica", "", 8.5)
    pdf.multi_cell(
        pdf.epw,
        4.5,
        _pdf_safe(
            f"Area: {conv['acre']:.4f} acres ({conv['cent']:.2f} cents) | "
            f"{conv['m2']:.2f} m2 | {conv['hectare']:.4f} ha | "
            f"{conv['sqyd']:.2f} sq yd | {conv['sqft']:.2f} sq ft\n"
            f"Perimeter: {perim_m:.2f} m | CRS: {parcel.projected_crs or parcel.crs}"
        ),
        new_x="LMARGIN",
        new_y="NEXT",
    )
    if edge_lengths_m:
        edges_str = ", ".join(
            f"S{idx + 1}: {val:.2f} m" for idx, val in enumerate(edge_lengths_m[:16])
        )
        pdf.multi_cell(
            pdf.epw,
            4.5,
            _pdf_safe(f"Boundary Segments (map/draft derived): {edges_str}"),
            new_x="LMARGIN",
            new_y="NEXT",
        )
    pdf.ln(2)

    # Draw Parcel Boundary Map if geometry exists
    if geometry_version and geometry_version.projected_geometry_geojson:
        p_geom = shape(geometry_version.projected_geometry_geojson["geometry"])
        minx, miny, maxx, maxy = p_geom.bounds
        span_x = max(maxx - minx, 1.0)
        span_y = max(maxy - miny, 1.0)
        box_x, box_y, box_w, box_h = 15.0, pdf.get_y() + 2.0, 180.0, 82.0
        scale = min((box_w - 16.0) / span_x, (box_h - 14.0) / span_y)
        off_x = box_x + (box_w - span_x * scale) / 2.0
        off_y = box_y + (box_h - span_y * scale) / 2.0

        def _tx(px: float, py: float) -> tuple[float, float]:
            return off_x + (px - minx) * scale, box_y + box_h - (
                off_y - box_y + (py - miny) * scale
            )

        pdf.set_draw_color(203, 213, 225)
        pdf.rect(box_x, box_y, box_w, box_h)
        pdf.set_draw_color(3, 105, 161)
        pdf.set_fill_color(224, 242, 254)
        for ring in _extract_rings(p_geom):
            pts_pdf = [_tx(px, py) for px, py in ring]
            pdf.polygon(pts_pdf, style="DF")

        # Draw marked location/site features
        for feat in geometry_version.site_features_json:
            fg = shape(feat["projected_geometry"])
            pdf.set_draw_color(217, 119, 6)
            if fg.geom_type in {"Polygon", "MultiPolygon"}:
                for ring in _extract_rings(fg):
                    pdf.polygon([_tx(px, py) for px, py in ring], style="D")
            elif fg.geom_type == "LineString":
                coords = list(fg.coords)
                for idx in range(len(coords) - 1):
                    x1, y1 = _tx(float(coords[idx][0]), float(coords[idx][1]))
                    x2, y2 = _tx(float(coords[idx + 1][0]), float(coords[idx + 1][1]))
                    pdf.line(x1, y1, x2, y2)
            elif fg.geom_type == "Point":
                cx, cy = _tx(float(fg.x), float(fg.y))
                pdf.circle(cx, cy, 1.5, style="F")

        pdf.set_y(box_y + box_h + 4.0)
        if geometry_version.site_features_json:
            pdf.set_font("Helvetica", "B", 9.5)
            pdf.cell(pdf.epw, 5, "Marked Land Features by Location", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Helvetica", "", 8)
            for feat in geometry_version.site_features_json:
                pdf.multi_cell(
                    pdf.epw,
                    4.2,
                    _pdf_safe(
                        f"- {feat.get('label', 'Feature')} "
                        f"({feat.get('feature_type', 'other')}): "
                        f"area={feat.get('area_sqm', 0):.1f} m2, "
                        f"len={feat.get('length_m', 0):.1f} m"
                    ),
                    new_x="LMARGIN",
                    new_y="NEXT",
                )

    raw_out = pdf.output()
    return (
        bytes(raw_out)
        if isinstance(raw_out, (bytes, bytearray))
        else str(raw_out).encode("latin-1")
    )
