import type { LayoutDetail, PlotGeometryInput } from "../types/api";

export type Ring = number[][];

export function extractPolygons(geojson: Record<string, unknown> | null): Ring[][] {
  if (!geojson) return [];
  const geom =
    geojson.type === "Feature"
      ? (geojson.geometry as Record<string, unknown> | undefined)
      : geojson;
  if (!geom || !geom.coordinates) return [];
  if (geom.type === "Polygon") return [geom.coordinates as Ring[]];
  if (geom.type === "MultiPolygon") return geom.coordinates as Ring[][];
  return [];
}

export function getExteriorVertices(geojson: Record<string, unknown>): number[][] {
  const polys = extractPolygons(geojson);
  const ring = polys[0]?.[0] ?? [];
  if (
    ring.length > 1 &&
    ring[0][0] === ring[ring.length - 1][0] &&
    ring[0][1] === ring[ring.length - 1][1]
  ) {
    return ring.slice(0, -1).map((pt) => [Number(pt[0]), Number(pt[1])]);
  }
  return ring.map((pt) => [Number(pt[0]), Number(pt[1])]);
}

export function makePolygonGeojson(vertices: number[][]): Record<string, unknown> {
  const closed = vertices.length > 0 ? [...vertices, [vertices[0][0], vertices[0][1]]] : [];
  return {
    type: "Feature",
    properties: {},
    geometry: {
      type: "Polygon",
      coordinates: [closed],
    },
  };
}

export function toDraftPlots(layout: LayoutDetail): PlotGeometryInput[] {
  return layout.plots.map((p) => ({
    plot_id: p.id,
    owner_id: p.owner_id,
    plot_label: p.plot_label,
    target_area: p.target_area,
    geometry_geojson: p.geometry_geojson,
  }));
}

export function moveVertexInDraft(
  draftPlots: PlotGeometryInput[],
  plotIdx: number,
  vertexIdx: number,
  x: number,
  y: number,
): PlotGeometryInput[] {
  const target = draftPlots[plotIdx];
  if (!target) return draftPlots;
  const verts = getExteriorVertices(target.geometry_geojson);
  if (!verts[vertexIdx]) return draftPlots;
  const nextVerts = verts.map((pt, idx) => (idx === vertexIdx ? [x, y] : pt));
  return draftPlots.map((p, idx) =>
    idx === plotIdx ? { ...p, geometry_geojson: makePolygonGeojson(nextVerts) } : p,
  );
}

export function insertVertexInDraft(
  draftPlots: PlotGeometryInput[],
  plotIdx: number,
  afterVertexIdx: number,
): PlotGeometryInput[] {
  const target = draftPlots[plotIdx];
  if (!target) return draftPlots;
  const verts = getExteriorVertices(target.geometry_geojson);
  const curr = verts[afterVertexIdx];
  const next = verts[(afterVertexIdx + 1) % verts.length];
  if (!curr || !next) return draftPlots;
  const midPt = [
    Number(((curr[0] + next[0]) / 2).toFixed(3)),
    Number(((curr[1] + next[1]) / 2).toFixed(3)),
  ];
  const nextVerts = [
    ...verts.slice(0, afterVertexIdx + 1),
    midPt,
    ...verts.slice(afterVertexIdx + 1),
  ];
  return draftPlots.map((p, idx) =>
    idx === plotIdx ? { ...p, geometry_geojson: makePolygonGeojson(nextVerts) } : p,
  );
}
