/**
 * Liquid glass, look "Studio Frost", for the parts of the page that are glass
 * (the blocked pane and the tiles). An SVG displacement map bends what is behind
 * the element (backdrop-filter), and one image on top carries the glass colour
 * and the light on its edge. The element keeps its size, place and content.
 *
 * Lens maths: Liquid Glass Studio, Charles Yin, MIT,
 * https://github.com/iyinchao/liquid-glass-studio (rewritten as small functions).
 *
 * Only Chromium draws `backdrop-filter: url()`; that is the only browser this
 * extension runs in. Reduced transparency or more contrast: no glass at all.
 */
const LENS = { thickness: 12, bend: 8, index: 1.3, fresnel: [26, 0.3, 0.2], glare: [22, 0.3, 0.55, 0.5, 0.45], angle: -45 };
const FILL = 0.6, BLUR = 24, SAT = 1.6;

const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));

/** Distance from the pixel to the glass edge (inside is positive) and the direction out of the glass. */
function edge(x, y, g, r = g.r) {
  const px = x - g.w / 2, py = y - g.h / 2, qx = Math.abs(px) - g.w / 2 + r, qy = Math.abs(py) - g.h / 2 + r;
  const sx = px < 0 ? -1 : 1, sy = py < 0 ? -1 : 1;
  if (qx > 0 && qy > 0) { const l = Math.hypot(qx, qy); return { d: r - l, nx: (sx * qx) / l, ny: (sy * qy) / l }; }
  return qx > qy ? { d: r - qx, nx: sx, ny: 0 } : { d: r - qy, nx: 0, ny: sy };
}
/** As `edge`, but the direction turns smoothly over the rim, so a corner shows no seam. */
function rimEdge(x, y, g, rim) {
  const { d } = edge(x, y, g), { nx, ny } = edge(x, y, g, clamp(rim, g.r, Math.min(g.w, g.h) / 2));
  return { d, nx, ny };
}

/** How far, in px, the glass moves the point it shows at (x, y): Snell's law on the rim. */
function bend(x, y, g) {
  const { d, nx, ny } = rimEdge(x, y, g, LENS.thickness);
  if (d >= LENS.thickness || d < 0) return [0, 0];
  const ti = Math.asin((1 - d / LENS.thickness) ** 2), m = Math.tan(ti - Math.asin(Math.sin(ti) / LENS.index)) * LENS.bend;
  return [-nx * m, -ny * m];
}

/** How much white light the glass adds at (x, y), 0 to 1: a Fresnel edge and an angled glare. */
function shine(x, y, g) {
  const { d, nx, ny } = edge(x, y, g);
  if (d < 0 || d >= LENS.thickness) return 0;
  const fall = (range, hard) => clamp((1 - (d * (500 / range) ** 2) / 1500 + hard) ** 5);
  const a = Math.atan2(-ny, nx), turn = (LENS.angle * Math.PI) / 180, lobe = 0.5 + 0.5 * Math.sin((a - Math.PI / 4 + turn) * 2);
  const far = Math.cos(a - (Math.PI / 2 - turn)) < 0;
  const angled = clamp((lobe * 1.2 * (far ? LENS.glare[3] : 1) * LENS.glare[4]) ** (0.1 + LENS.glare[2] * 2));
  return 1 - (1 - fall(LENS.fresnel[0], LENS.fresnel[1]) * LENS.fresnel[2] * 0.7) * (1 - angled * fall(LENS.glare[0], LENS.glare[1]));
}

function rgbOf(css) {
  const c = document.createElement("canvas"); c.width = c.height = 1;
  const x = c.getContext("2d", { willReadFrequently: true });
  x.fillStyle = css; x.fillRect(0, 0, 1, 1);
  const [r, g, b] = x.getImageData(0, 0, 1, 1).data;
  return [r, g, b];
}

const paint = (w, h, each) => {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  const x = c.getContext("2d"), img = x.createImageData(w, h);
  for (let py = 0, i = 0; py < h; py++) for (let px = 0; px < w; px++, i += 4) each(px, py, img.data, i);
  x.putImageData(img, 0, 0);
  return c.toDataURL();
};
const mirror = (v, max) => clamp(v < 0 ? -v : v > max ? 2 * max - v : v, 0, max);

const NS = "http://www.w3.org/2000/svg";
let defs, count = 0;
const off = () => matchMedia("(prefers-reduced-transparency: reduce), (prefers-contrast: more)").matches;

/** Turn `el` into liquid glass. Returns a function that puts it back as it was. */
export function applyGlass(el) {
  if (off()) return () => {};
  const tint = rgbOf(getComputedStyle(el).backgroundColor);
  if (!defs) { defs = document.createElementNS(NS, "svg"); defs.setAttribute("aria-hidden", "true"); defs.style.cssText = "position:absolute;width:0;height:0"; document.body.append(defs); }
  const filter = document.createElementNS(NS, "filter");
  filter.id = `liquid-glass-${++count}`;
  for (const [k, v] of [["x", "0"], ["y", "0"], ["width", "100%"], ["height", "100%"], ["color-interpolation-filters", "sRGB"]]) filter.setAttribute(k, v);
  defs.append(filter);
  let raf = 0, size = "";

  const build = () => {
    raf = 0;
    const w = el.offsetWidth, h = el.offsetHeight;
    if (!w || !h || size === `${w}x${h}`) return;
    size = `${w}x${h}`;
    const g = { w, h, r: parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0 };

    // 1. The bend: where each pixel takes its colour from. Points past the element fold back in.
    const move = new Float32Array(w * h * 2);
    let top = 0;
    for (let y = 0, i = 0; y < h; y++) for (let x = 0; x < w; x++, i += 2) {
      const [dx, dy] = bend(x + 0.5, y + 0.5, g);
      move[i] = mirror(x + 0.5 + dx, w) - x - 0.5;
      move[i + 1] = mirror(y + 0.5 + dy, h) - y - 0.5;
      top = Math.max(top, Math.abs(move[i]), Math.abs(move[i + 1]));
    }
    const scale = Math.max(1, Math.ceil(top * 2.1));
    const map = paint(w, h, (x, y, o, i) => { const j = (y * w + x) * 2; o[i] = 128 + (move[j] / scale) * 255; o[i + 1] = 128 + (move[j + 1] / scale) * 255; o[i + 2] = 128; o[i + 3] = 255; });
    filter.innerHTML = `<feImage href="${map}" x="0" y="0" width="${w}" height="${h}" preserveAspectRatio="none" result="map"/>`
      + `<feDisplacementMap in="SourceGraphic" in2="map" scale="${scale.toFixed(2)}" xChannelSelector="R" yChannelSelector="G"/>`;

    // 2. The glass itself: its colour, and the light on its edge.
    const k = Math.min(window.devicePixelRatio || 1, 2);
    const sheen = paint(Math.round(w * k), Math.round(h * k), (px, py, o, i) => {
      const x = (px + 0.5) / k, y = (py + 0.5) / k, cover = clamp(edge(x, y, g).d + 0.5);
      const light = shine(x, y, g), a = 1 - (1 - FILL) * (1 - light);
      for (let c = 0; c < 3; c++) o[i + c] = (tint[c] * FILL * (1 - light) + 255 * light) / a;
      o[i + 3] = a * cover * 255;
    });
    el.style.setProperty("background", `url(${sheen}) 0 0 / 100% 100% no-repeat`);
    el.style.setProperty("backdrop-filter", `blur(${BLUR}px) url(#${filter.id}) saturate(${SAT})`);
    el.style.setProperty("-webkit-backdrop-filter", `blur(${BLUR}px) saturate(${SAT})`);
  };
  const queue = () => { raf ||= requestAnimationFrame(build); };
  const watch = new ResizeObserver(queue);
  watch.observe(el);
  build();
  return () => {
    watch.disconnect();
    if (raf) cancelAnimationFrame(raf);
    filter.remove();
    for (const p of ["background", "backdrop-filter", "-webkit-backdrop-filter"]) el.style.removeProperty(p);
  };
}
