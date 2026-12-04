// Vector shape extraction (fills, gradients, strokes) with page-top coordinates. Shared by dump-shapes and auto-build.
import * as pdfjs from 'pdfjs-dist/legacy/build/pdf.mjs';
const O = pdfjs.OPS;
const mul = (m, n) => [m[0]*n[0]+m[2]*n[1], m[1]*n[0]+m[3]*n[1], m[0]*n[2]+m[2]*n[3], m[1]*n[2]+m[3]*n[3], m[0]*n[4]+m[2]*n[5]+m[4], m[1]*n[4]+m[3]*n[5]+m[5]];
const hex = (args) => (typeof args[0] === 'string' ? args[0] : '#' + [...args].slice(0, 3).map((v) => Math.round(v).toString(16).padStart(2, '0')).join('')).toUpperCase();

export async function pageShapes(page) {
  const H = page.getViewport({ scale: 1 }).height; const ops = await page.getOperatorList();
  let ctm = [1, 0, 0, 1, 0, 0], fill = '#000000', stroke = '#000000', alpha = 1, lw = 1, path = null; const st = []; const out = [];
  const bbox = (mm) => { const p = [[mm[0], mm[1]], [mm[2], mm[3]], [mm[0], mm[3]], [mm[2], mm[1]]].map(([x, y]) => [ctm[0]*x+ctm[2]*y+ctm[4], ctm[1]*x+ctm[3]*y+ctm[5]]); const xs = p.map((q) => q[0]), ys = p.map((q) => q[1]); return { x0: Math.min(...xs), x1: Math.max(...xs), top: H - Math.max(...ys), bot: H - Math.min(...ys) }; };
  const scale = () => Math.sqrt(Math.abs(ctm[0] * ctm[3] - ctm[1] * ctm[2]));
  for (let i = 0; i < ops.fnArray.length; i++) {
    const f = ops.fnArray[i], g = ops.argsArray[i];
    if (f === O.save) st.push([ctm, fill, stroke, alpha, lw]);
    else if (f === O.restore) [ctm, fill, stroke, alpha, lw] = st.pop() || [ctm, fill, stroke, alpha, lw];
    else if (f === O.transform) ctm = mul(ctm, g);
    else if (f === O.setFillRGBColor) fill = hex(g);
    else if (f === O.setStrokeRGBColor) stroke = hex(g);
    else if (f === O.setFillGray) fill = hex([g[0] * 255, g[0] * 255, g[0] * 255]);
    else if (f === O.setLineWidth) lw = g[0];
    else if (f === O.setGState) { for (const [k, v] of g[0] || []) { if (k === 'ca') alpha = v; if (k === 'LW') lw = v; } }
    else if (f === O.constructPath) {
      const codes = g[0] || []; const curved = codes.some((c) => c === O.curveTo || c === O.curveTo2 || c === O.curveTo3);
      const rect = codes.length === 1 && codes[0] === O.rectangle;
      path = g[2] ? { ...bbox(g[2]), curved, rect, segs: codes.length } : null;
    } else if ((f === O.fill || f === O.eoFill || f === O.fillStroke || f === O.eoFillStroke) && path) {
      out.push({ kind: 'fill', color: fill, alpha, ...path }); if (f === O.fillStroke || f === O.eoFillStroke) out.push({ kind: 'stroke', color: stroke, alpha, lw: lw * scale(), ...path }); path = null;
    } else if ((f === O.stroke || f === O.closeStroke) && path) { out.push({ kind: 'stroke', color: stroke, alpha, lw: lw * scale(), ...path }); path = null; }
    else if (f === O.shadingFill) { out.push({ kind: 'shading', alpha, ...(path || { x0: 0, x1: 0, top: 0, bot: 0 }) }); }
    else if (f === O.endPath) { /* clip path: keep for a following shadingFill */ }
    else if (f === O.paintImageXObject || f === O.paintImageMaskXObject || f === O.paintInlineImageXObject) out.push({ kind: 'image', id: typeof g[0] === 'string' ? g[0] : 'inline', x0: 0, x1: 0, top: 0, bot: 0 });
    if (out.length && out[out.length - 1].seq === undefined) out[out.length - 1].seq = i;
  }
  return out.map((s) => ({ ...s, w: s.x1 - s.x0, h: s.bot - s.top }));
}
