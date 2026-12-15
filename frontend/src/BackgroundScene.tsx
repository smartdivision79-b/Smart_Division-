import { useMemo } from "react";

/**
 * Decorative, non-interactive background for Smart Division.
 * Mounted in its own React root (see main.tsx) so it never touches App state,
 * routing, API calls or any existing component.
 */

// ---- Topographic contour generation ---------------------------------------
function contour(cx: number, cy: number, r: number, seed: number): string {
  const n = 72;
  let d = "";
  for (let i = 0; i <= n; i++) {
    const a = (i / n) * Math.PI * 2;
    const wobble =
      1 +
      0.1 * Math.sin(a * 3 + seed) +
      0.06 * Math.sin(a * 5 + seed * 1.7) +
      0.04 * Math.cos(a * 2 + seed * 0.6);
    const x = cx + Math.cos(a) * r * wobble * 1.35;
    const y = cy + Math.sin(a) * r * wobble * 0.8;
    d += `${i === 0 ? "M" : "L"}${x.toFixed(1)} ${y.toFixed(1)} `;
  }
  return `${d}Z`;
}

const COORDS = [
  { t: "N 17.3850°  E 78.4867°", x: "8%", y: "18%", d: "0s" },
  { t: "N 16.5062°  E 80.6480°", x: "78%", y: "12%", d: "3s" },
  { t: "N 15.8281°  E 78.0373°", x: "14%", y: "78%", d: "6s" },
  { t: "N 14.6819°  E 77.6006°", x: "70%", y: "84%", d: "9s" },
];

export function BackgroundScene() {
  const contours = useMemo(() => {
    const out: { d: string; orange: boolean }[] = [];
    for (let i = 1; i <= 7; i++) {
      out.push({ d: contour(430, 330, i * 52, 1.2), orange: i % 3 === 0 });
    }
    for (let i = 1; i <= 6; i++) {
      out.push({ d: contour(1030, 520, i * 48, 3.4), orange: i % 3 === 0 });
    }
    return out;
  }, []);

  const particles = useMemo(
    () =>
      Array.from({ length: 22 }, (_, i) => ({
        left: `${(i * 37.7 + 11) % 100}%`,
        top: `${(i * 61.8 + 7) % 100}%`,
        size: 2 + (i % 3),
        dur: 14 + (i % 6) * 3,
        delay: -((i * 1.7) % 14),
        orange: i % 2 === 0,
      })),
    [],
  );

  return (
    <div className="sd-scene" aria-hidden="true">
      <div className="sd-scene-glow" />
      <div className="sd-scene-grid" />

      <svg
        className="sd-scene-topo"
        viewBox="0 0 1400 800"
        preserveAspectRatio="xMidYMid slice"
        focusable="false"
      >
        {contours.map((c, i) => (
          <path
            key={i}
            d={c.d}
            fill="none"
            stroke={c.orange ? "#f97316" : "#2563eb"}
            strokeOpacity={c.orange ? 0.2 : 0.15}
            strokeWidth={1.2}
            strokeDasharray="7 11"
            style={{ animationDelay: `${-i * 1.3}s` }}
            className="sd-contour"
          />
        ))}
      </svg>

      <div className="sd-scene-particles">
        {particles.map((p, i) => (
          <span
            key={i}
            style={{
              left: p.left,
              top: p.top,
              width: p.size,
              height: p.size,
              animationDuration: `${p.dur}s`,
              animationDelay: `${p.delay}s`,
              background: p.orange ? "#fb923c" : "#60a5fa",
            }}
          />
        ))}
      </div>

      {COORDS.map((c) => (
        <span
          key={c.t}
          className="sd-scene-coord"
          style={{ left: c.x, top: c.y, animationDelay: c.d }}
        >
          {c.t}
        </span>
      ))}
    </div>
  );
}

export default BackgroundScene;
