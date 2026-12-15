/**
 * Smart Division — motion enhancer
 * ---------------------------------------------------------------------------
 * Visual-only helpers. This module:
 *   • never edits React state, props, handlers, routes, text or API calls
 *   • never injects/removes DOM nodes inside your components
 *   • only toggles data-* attributes / CSS custom properties that theme.css reads
 *   • does not stop or alter any event (listeners are passive and non-capturing-blocking)
 *   • does nothing when the user prefers reduced motion
 */

const REVEAL_SELECTOR = [
  "main .rounded-xl.border",
  "main h2",
  "main > div > .grid > *",
].join(",");

const SKIP_ANCESTORS = ".leaflet-container, .maplibregl-map, canvas, .fixed";
const SKIP_DESCENDANTS = ".leaflet-container, .maplibregl-map, canvas";

export function initMotion(): void {
  if (typeof window === "undefined" || typeof document === "undefined") return;
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;

  // ---- 1. Click ripple on buttons / tabs (purely decorative) ---------------
  document.addEventListener(
    "pointerdown",
    (event) => {
      const target = event.target as Element | null;
      const el = target?.closest?.("button, [role='tab']") as HTMLElement | null;
      if (!el || (el as HTMLButtonElement).disabled) return;
      const rect = el.getBoundingClientRect();
      el.style.setProperty("--sd-rx", `${event.clientX - rect.left}px`);
      el.style.setProperty("--sd-ry", `${event.clientY - rect.top}px`);
      el.removeAttribute("data-sd-rip");
      void el.offsetWidth; // restart the animation
      el.setAttribute("data-sd-rip", "");
      window.setTimeout(() => el.removeAttribute("data-sd-rip"), 700);
    },
    { passive: true },
  );

  // ---- 1b. Scroll position -> CSS variable (drives background parallax) ------
  let ticking = false;
  window.addEventListener(
    "scroll",
    () => {
      if (ticking) return;
      ticking = true;
      window.requestAnimationFrame(() => {
        document.documentElement.style.setProperty("--sd-scroll", String(window.scrollY));
        ticking = false;
      });
    },
    { passive: true },
  );

  // ---- 2. Scroll reveal -----------------------------------------------------
  if (!("IntersectionObserver" in window)) return;

  const io = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        const el = entry.target as HTMLElement;
        io.unobserve(el);
        el.setAttribute("data-sd-reveal", "in");
      });
    },
    { threshold: 0.08, rootMargin: "0px 0px -6% 0px" },
  );

  let scheduled = false;
  let batchIndex = 0;

  function tagNew(): void {
    scheduled = false;
    batchIndex = 0;
    document.querySelectorAll<HTMLElement>(REVEAL_SELECTOR).forEach((el) => {
      if (el.hasAttribute("data-sd-reveal")) return;
      if (el.closest(SKIP_ANCESTORS)) return;
      if (el.matches(SKIP_ANCESTORS)) return;
      if (el.querySelector(SKIP_DESCENDANTS)) return;
      if (el.classList.contains("absolute")) return;
      // Stagger siblings revealed in the same pass for a cascading feel.
      el.style.setProperty("--sd-delay", `${Math.min(batchIndex++, 8) * 70}ms`);
      el.setAttribute("data-sd-reveal", "out");
      io.observe(el);
    });
  }

  function schedule(): void {
    if (scheduled) return;
    scheduled = true;
    window.requestAnimationFrame(tagNew);
  }

  const mo = new MutationObserver(schedule);
  mo.observe(document.getElementById("root") ?? document.body, {
    childList: true,
    subtree: true,
  });
  schedule();

  // Safety net: never leave content hidden if an observer callback is missed.
  window.setTimeout(() => {
    document
      .querySelectorAll<HTMLElement>('[data-sd-reveal="out"]')
      .forEach((el) => {
        const r = el.getBoundingClientRect();
        if (r.top < window.innerHeight && r.bottom > 0) {
          el.setAttribute("data-sd-reveal", "in");
        }
      });
  }, 2500);
}
