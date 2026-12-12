import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import type { Model3DScene, UnitSystem } from "../types/api";
import { formatAreaFromSqm, formatLengthFromMeters } from "../utils/units";

interface DigitalTwin3DProps {
  scene: Model3DScene;
  unitSystem: UnitSystem;
  highlightedOwnerId: string | null;
  onHighlightOwner: (ownerId: string | null) => void;
}

const PLOT_HEX_PALETTE = [
  0x38bdf8, 0x34d399, 0xfbbf24, 0xa78bfa, 0xfb7185, 0x2dd4bf, 0xf97316, 0x60a5fa,
];

type CameraPreset = "isometric" | "top_2d" | "street_level";

function buildShapeFromRing(ring: number[][], cx: number, cy: number): THREE.Shape | null {
  if (ring.length < 3) return null;
  const shape = new THREE.Shape();
  ring.forEach(([x, y], idx) => {
    // 2D shape in XY; after rotateX(-PI/2), shape X -> world X, shape Y -> world -Z (so north = +Y)
    const lx = x - cx;
    const ly = y - cy;
    if (idx === 0) shape.moveTo(lx, ly);
    else shape.lineTo(lx, ly);
  });
  return shape;
}

export function DigitalTwin3D({
  scene,
  unitSystem,
  highlightedOwnerId,
  onHighlightOwner,
}: DigitalTwin3DProps) {
  const mountRef = useRef<HTMLDivElement | null>(null);
  const [preset, setPreset] = useState<CameraPreset>("isometric");
  const [showPlots, setShowPlots] = useState(true);
  const [showRoads, setShowRoads] = useState(true);
  const [showShared, setShowShared] = useState(true);
  const [showSiteFeatures, setShowSiteFeatures] = useState(true);
  const [showBuildings, setShowBuildings] = useState(true);
  const [showTerrain, setShowTerrain] = useState(true);
  const [showFlowPaths, setShowFlowPaths] = useState(true);
  const [webglUnavailable, setWebglUnavailable] = useState(false);

  const bounds = scene.bounds_projected;
  const cx = bounds.length === 4 ? (bounds[0] + bounds[2]) / 2 : 50;
  const cy = bounds.length === 4 ? (bounds[1] + bounds[3]) / 2 : 30;
  const span =
    bounds.length === 4 ? Math.max(bounds[2] - bounds[0], bounds[3] - bounds[1], 20) : 100;

  useEffect(() => {
    const container = mountRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true });
    } catch {
      setWebglUnavailable(true);
      return;
    }
    setWebglUnavailable(false);

    const width = Math.max(container.clientWidth, 480);
    const height = 380;
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    container.innerHTML = "";
    container.appendChild(renderer.domElement);

    const threeScene = new THREE.Scene();
    threeScene.background = new THREE.Color(0xf8fafc);

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.5, span * 20);
    let theta = preset === "top_2d" ? 0 : Math.PI / 4;
    let phi =
      preset === "top_2d" ? 0.04 : preset === "street_level" ? Math.PI / 2.45 : Math.PI / 3.4;
    let radius =
      preset === "top_2d" ? span * 1.45 : preset === "street_level" ? span * 0.9 : span * 1.35;

    const updateCamera = () => {
      const clampedPhi = Math.max(0.03, Math.min(Math.PI / 2.05, phi));
      camera.position.set(
        radius * Math.sin(clampedPhi) * Math.sin(theta),
        radius * Math.cos(clampedPhi),
        radius * Math.sin(clampedPhi) * Math.cos(theta),
      );
      camera.lookAt(0, 0, 0);
    };
    updateCamera();

    // Lighting
    threeScene.add(new THREE.AmbientLight(0xffffff, 0.72));
    const sun = new THREE.DirectionalLight(0xffffff, 0.75);
    sun.position.set(span, span * 1.2, span * 0.8);
    threeScene.add(sun);

    // Base conceptual grid
    const gridHelper = new THREE.GridHelper(span * 1.8, 18, 0xcbd5e1, 0xe2e8f0);
    gridHelper.position.y = -0.15;
    threeScene.add(gridHelper);

    // Terrain DEM Surface Mesh OR Flat Conceptual Plane
    const terrainMeta = scene.terrain_metadata as
      | {
          elevation_grid?: number[][];
          x_min?: number;
          y_min?: number;
          resolution_m?: number;
          min_elevation_m?: number;
        }
      | null;

    if (showTerrain && scene.has_terrain_elevation && terrainMeta?.elevation_grid) {
      const elev = terrainMeta.elevation_grid;
      const rows = elev.length;
      const cols = elev[0]?.length ?? 0;
      const res = Number(terrainMeta.resolution_m ?? 25);
      const xMin = Number(terrainMeta.x_min ?? 0);
      const yMin = Number(terrainMeta.y_min ?? 0);
      const minZ = Number(terrainMeta.min_elevation_m ?? 0);
      if (rows >= 2 && cols >= 2) {
        const w = (cols - 1) * res;
        const h = (rows - 1) * res;
        const planeGeo = new THREE.PlaneGeometry(w, h, cols - 1, rows - 1);
        planeGeo.rotateX(-Math.PI / 2);
        const pos = planeGeo.attributes.position;
        for (let r = 0; r < rows; r += 1) {
          for (let c = 0; c < cols; c += 1) {
            const vertIdx = (rows - 1 - r) * cols + c;
            if (vertIdx < pos.count) {
              pos.setY(vertIdx, elev[r][c] - minZ);
            }
          }
        }
        planeGeo.computeVertexNormals();
        const terrainMat = new THREE.MeshStandardMaterial({
          color: 0xd9f99d,
          transparent: true,
          opacity: 0.48,
          side: THREE.DoubleSide,
          wireframe: false,
        });
        const terrainMesh = new THREE.Mesh(planeGeo, terrainMat);
        terrainMesh.position.set(xMin + w / 2 - cx, -0.08, -(yMin + h / 2 - cy));
        threeScene.add(terrainMesh);
      }
    }

    const sampleElevAt = (wx: number, wy: number): number => {
      if (!scene.has_terrain_elevation || !terrainMeta?.elevation_grid) return 0;
      const elev = terrainMeta.elevation_grid;
      const res = Number(terrainMeta.resolution_m ?? 25);
      const r = Math.max(0, Math.min(elev.length - 1, Math.round((wy - Number(terrainMeta.y_min ?? 0)) / res)));
      const c = Math.max(0, Math.min((elev[0]?.length ?? 1) - 1, Math.round((wx - Number(terrainMeta.x_min ?? 0)) / res)));
      return elev[r][c] - Number(terrainMeta.min_elevation_m ?? 0);
    };

    // Parcel boundary outline
    scene.parcel_rings.forEach((ring) => {
      const pts = ring.map(([x, y]) => new THREE.Vector3(x - cx, 0.25, -(y - cy)));
      const lineGeo = new THREE.BufferGeometry().setFromPoints(pts);
      threeScene.add(new THREE.Line(lineGeo, new THREE.LineBasicMaterial({ color: 0x0f172a })));
    });

    // Plots
    if (showPlots) {
      scene.plots.forEach((p, idx) => {
        const isHl = highlightedOwnerId === null || highlightedOwnerId === p.owner_id;
        const color = PLOT_HEX_PALETTE[idx % PLOT_HEX_PALETTE.length];
        p.rings.forEach((ring) => {
          const shp = buildShapeFromRing(ring, cx, cy);
          if (!shp) return;
          const extrude = new THREE.ExtrudeGeometry(shp, { depth: 0.35, bevelEnabled: false });
          extrude.rotateX(-Math.PI / 2);
          const mesh = new THREE.Mesh(
            extrude,
            new THREE.MeshStandardMaterial({
              color,
              transparent: true,
              opacity: isHl ? 0.8 : 0.22,
            }),
          );
          mesh.position.y = sampleElevAt(p.centroid[0], p.centroid[1]);
          threeScene.add(mesh);
        });
      });
    }

    // Roads
    if (showRoads) {
      scene.roads.forEach((r) => {
        r.rings.forEach((ring) => {
          const shp = buildShapeFromRing(ring, cx, cy);
          if (!shp) return;
          const geo = new THREE.ExtrudeGeometry(shp, { depth: 0.22, bevelEnabled: false });
          geo.rotateX(-Math.PI / 2);
          threeScene.add(
            new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0x475569 })),
          );
        });
      });
    }

    // Shared Areas
    if (showShared) {
      scene.shared_areas.forEach((sa) => {
        sa.rings.forEach((ring) => {
          const shp = buildShapeFromRing(ring, cx, cy);
          if (!shp) return;
          const geo = new THREE.ExtrudeGeometry(shp, { depth: 0.3, bevelEnabled: false });
          geo.rotateX(-Math.PI / 2);
          threeScene.add(
            new THREE.Mesh(
              geo,
              new THREE.MeshStandardMaterial({ color: 0xef4444, transparent: true, opacity: 0.65 }),
            ),
          );
        });
      });
    }

    // Site Features (trees as green cones/cylinders, buildings as existing gray blocks)
    if (showSiteFeatures) {
      scene.site_features.forEach((sf) => {
        if (sf.feature_type === "tree" && sf.point) {
          const crown = new THREE.Mesh(
            new THREE.ConeGeometry(1.8, 5.2, 8),
            new THREE.MeshStandardMaterial({ color: 0x16a34a }),
          );
          crown.position.set(sf.point[0] - cx, 2.8, -(sf.point[1] - cy));
          threeScene.add(crown);
        } else {
          sf.rings.forEach((ring) => {
            const shp = buildShapeFromRing(ring, cx, cy);
            if (!shp) return;
            const geo = new THREE.ExtrudeGeometry(shp, { depth: 2.5, bevelEnabled: false });
            geo.rotateX(-Math.PI / 2);
            threeScene.add(
              new THREE.Mesh(geo, new THREE.MeshStandardMaterial({ color: 0x94a3b8 })),
            );
          });
        }
      });
    }

    // Conceptual Buildings
    if (showBuildings) {
      scene.buildings.forEach((b) => {
        const geom = (b.footprint_geometry as { geometry?: { coordinates?: number[][][] } })
          ?.geometry;
        const coords = geom?.coordinates?.[0] ?? [];
        const shp = buildShapeFromRing(coords, cx, cy);
        if (!shp) return;
        const heightM = Number(b.parameters_json?.height_m ?? 6.4);
        const geo = new THREE.ExtrudeGeometry(shp, { depth: heightM, bevelEnabled: false });
        geo.rotateX(-Math.PI / 2);
        const bColor =
          b.status === "outside_envelope" ? 0xe11d48 : b.status === "warning" ? 0xf59e0b : 0x0ea5e9;
        const mesh = new THREE.Mesh(
          geo,
          new THREE.MeshStandardMaterial({ color: bColor, transparent: true, opacity: 0.88 }),
        );
        const parentPlot = scene.plots.find((pl) => pl.id === b.plot_id);
        const baseElev = parentPlot ? sampleElevAt(parentPlot.centroid[0], parentPlot.centroid[1]) : 0;
        mesh.position.y = baseElev + 0.35;
        threeScene.add(mesh);
      });
    }

    // Terrain Downhill Flow Paths
    if (showFlowPaths && scene.flow_paths.length > 0) {
      const minZ = Number(terrainMeta?.min_elevation_m ?? 0);
      scene.flow_paths.forEach((pathPts) => {
        const vecs = pathPts.map(
          ([x, y, z]) => new THREE.Vector3(x - cx, (z ?? minZ) - minZ + 0.65, -(y - cy)),
        );
        const lineGeo = new THREE.BufferGeometry().setFromPoints(vecs);
        threeScene.add(new THREE.Line(lineGeo, new THREE.LineBasicMaterial({ color: 0x2563eb })));
      });
    }

    const renderNow = () => renderer.render(threeScene, camera);
    renderNow();

    let dragging = false;
    let lastX = 0;
    let lastY = 0;

    const canvas = renderer.domElement;
    const onPointerDown = (e: PointerEvent) => {
      dragging = true;
      lastX = e.clientX;
      lastY = e.clientY;
    };
    const onPointerMove = (e: PointerEvent) => {
      if (!dragging) return;
      theta -= (e.clientX - lastX) * 0.008;
      phi -= (e.clientY - lastY) * 0.006;
      lastX = e.clientX;
      lastY = e.clientY;
      updateCamera();
      renderNow();
    };
    const onPointerUp = () => {
      dragging = false;
    };
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      radius = Math.max(span * 0.45, Math.min(span * 4.5, radius + e.deltaY * 0.08));
      updateCamera();
      renderNow();
    };

    canvas.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    canvas.addEventListener("wheel", onWheel, { passive: false });

    return () => {
      canvas.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      canvas.removeEventListener("wheel", onWheel);
      renderer.dispose();
    };
  }, [
    scene,
    preset,
    showPlots,
    showRoads,
    showShared,
    showSiteFeatures,
    showBuildings,
    showTerrain,
    showFlowPaths,
    highlightedOwnerId,
    cx,
    cy,
    span,
  ]);

  return (
    <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h4 className="text-sm font-semibold text-slate-900">
            3D Digital Land Twin — {scene.layout_name} (v{scene.layout_version})
          </h4>
          <p
            className={`text-xs font-medium ${
              scene.has_terrain_elevation ? "text-emerald-700" : "text-amber-800"
            }`}
          >
            {scene.surface_label}
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5 text-xs">
          {(
            [
              ["isometric", "Isometric 3D"],
              ["top_2d", "Top-Down 2D Sync"],
              ["street_level", "Street Level"],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => setPreset(key)}
              className={`rounded-lg border px-2.5 py-1 ${
                preset === key
                  ? "border-slate-900 bg-slate-900 text-white"
                  : "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {/* Toggleable 3D Layers */}
      <div className="flex flex-wrap items-center gap-3 text-xs text-slate-700">
        {[
          ["Plots", showPlots, setShowPlots],
          ["Roads", showRoads, setShowRoads],
          ["Shared Spaces", showShared, setShowShared],
          ["Site Features", showSiteFeatures, setShowSiteFeatures],
          ["Conceptual Buildings", showBuildings, setShowBuildings],
          ["Terrain Mesh", showTerrain, setShowTerrain],
          ["Flow Paths", showFlowPaths, setShowFlowPaths],
        ].map(([label, val, setter]) => (
          <label key={String(label)} className="flex items-center gap-1.5">
            <input
              type="checkbox"
              checked={Boolean(val)}
              onChange={(e) => (setter as (v: boolean) => void)(e.target.checked)}
            />
            {String(label)}
          </label>
        ))}
      </div>

      {/* WebGL Canvas (graceful summary fallback when headless WebGL unavailable) */}
      <div className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
        {webglUnavailable ? (
          <div className="space-y-2 p-5 text-xs text-slate-700">
            <p className="font-semibold text-slate-900">
              3D Geometry Synchronized ({scene.projected_crs}) — {scene.surface_mode}
            </p>
            <p>
              Synchronized {scene.plots.length} plots, {scene.roads.length} road(s),{" "}
              {scene.buildings.length} conceptual building(s), and {scene.flow_paths.length} flow
              path(s).
            </p>
            <p className="text-[11px] text-slate-500">
              WebGL hardware rendering activates automatically in a WebGL-capable browser.
            </p>
          </div>
        ) : (
          <div ref={mountRef} className="h-[380px] w-full cursor-grab" />
        )}
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="text-slate-500">Highlight owner:</span>
          <button
            type="button"
            onClick={() => onHighlightOwner(null)}
            className={`rounded-full border px-2 py-0.5 ${
              highlightedOwnerId === null
                ? "border-slate-900 bg-slate-900 text-white"
                : "border-slate-300 bg-white text-slate-700"
            }`}
          >
            All
          </button>
          {scene.plots.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() =>
                onHighlightOwner(highlightedOwnerId === p.owner_id ? null : p.owner_id)
              }
              className={`rounded-full border px-2 py-0.5 ${
                highlightedOwnerId === p.owner_id
                  ? "border-slate-900 bg-slate-900 text-white"
                  : "border-slate-300 bg-white text-slate-700"
              }`}
            >
              {p.plot_label} ({formatAreaFromSqm(p.actual_area, unitSystem)} •{" "}
              {formatLengthFromMeters(p.frontage_m, unitSystem)})
            </button>
          ))}
        </div>
        <span className="text-[11px] text-slate-500">{scene.disclaimer}</span>
      </div>
    </div>
  );
}
