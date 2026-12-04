#!/usr/bin/env node
// Writes a copy of a PDF with all text-drawing blocks (BT…ET) removed from every content stream and form XObject.
// The result shows graphics only: used to cut out icons, logos and artwork cleanly (no text baked in).
// Usage: node tools/strip-text.mjs <in.pdf> <out.pdf>
import fs from 'node:fs';
import zlib from 'node:zlib';
import { PDFDocument, PDFRawStream, PDFName, PDFArray } from 'pdf-lib';

const [inp, out] = process.argv.slice(2);
if (!out) { console.error('Usage: strip-text.mjs <in.pdf> <out.pdf>'); process.exit(1); }
const doc = await PDFDocument.load(fs.readFileSync(inp), { updateMetadata: false });
const strip = (src) => {
  // remove BT … ET blocks; tokens must be whole words (not inside names/strings is good enough for content streams)
  let s = src, n = 0;
  s = s.replace(/(^|[\s\]>)])BT[\s\S]*?(?:\s|\))ET(?=[\s]|$)/g, (m, pre) => { n++; return pre + ' '; });
  return [s, n];
};
let streams = 0, blocks = 0;
for (const [, obj] of doc.context.enumerateIndirectObjects()) {
  if (!(obj instanceof PDFRawStream)) continue;
  const dict = obj.dict;
  const subtype = dict.get(PDFName.of('Subtype'));
  if (subtype && subtype.toString() === '/Image') continue;
  const isForm = subtype && subtype.toString() === '/Form';
  const filter = dict.get(PDFName.of('Filter'));
  const filters = filter instanceof PDFArray ? filter.asArray().map(String) : filter ? [String(filter)] : [];
  if (filters.some((f) => f !== '/FlateDecode')) continue;
  let bytes = obj.contents;
  try { if (filters.length) bytes = zlib.inflateSync(Buffer.from(bytes)); } catch { continue; }
  const text = Buffer.from(bytes).toString('latin1');
  if (!isForm && !/\bBT\b/.test(text)) continue;
  if (!/\bBT\b/.test(text)) continue;
  const [s, n] = strip(text);
  if (!n) continue;
  const enc = zlib.deflateSync(Buffer.from(s, 'latin1'));
  const ns = doc.context.flateStream ? null : null; void ns;
  obj.contents = enc; // pdf-lib keeps the dict; Filter stays FlateDecode, update Length
  dict.set(PDFName.of('Filter'), PDFName.of('FlateDecode'));
  dict.set(PDFName.of('Length'), doc.context.obj(enc.length));
  streams++; blocks += n;
}
fs.writeFileSync(out, await doc.save({ useObjectStreams: false }));
console.log(`strip-text: removed ${blocks} text blocks from ${streams} streams → ${out}`);
