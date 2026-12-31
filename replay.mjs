// SPDX-License-Identifier: AGPL-3.0-only
// Compile only reviewed slices of the exact files below. Never import the editor.
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { createHash } from 'node:crypto';
import { runInNewContext } from 'node:vm';
import assert from 'node:assert/strict';

function pinned(root, path, ...hashes) {
  const text = readFileSync(join(root, path), 'utf8').replaceAll('\r\n', '\n');
  const index = hashes.indexOf(createHash('sha256').update(text).digest('hex'));
  if (index < 0) throw new Error('Unrecognized source version: ' + path);
  const lines = text.split('\n');
  return { index, lines: (first, last = first) => lines.slice(first - 1, last).join('\n') };
}

function inputs(editor, dist) {
  const main = pinned(editor, 'src/editor.js',
    '305678396ade494910ca76e8ca84030d3899d423ece18c4cc545593493edf892',
    '7403b74f3341d886196cf4d790addf440431798fffa9bbf0d29c01427675d712');
  const worker = pinned(editor, 'src/pdf-worker.js',
    'befbf2432f21610ab0cbb42ac1260134a802a6d3cfc523f62ee1df2e8c26767c',
    'd88dffec8e4e2aedf78b8cfefe31a262ed0f00aae4b0c9121ed323dfd3e4dc8a');
  if (main.index !== worker.index) throw new Error('Mixed entry points');
  const legacy = main.index === 1;
  const dir = legacy ? 'legacy/build/' : 'build/';
  const api = pinned(dist, dir + 'pdf.mjs', legacy
    ? '91e29f812c593904e8d48d022db5ddf93e3443575d4765ac9bfbb42494cfbd8d'
    : '495588717f62303a839e91a5343deebf1b41f52e2f9f6361e73dee6ea6a4355e');
  const background = pinned(dist, dir + 'pdf.worker.mjs', legacy
    ? 'df3bf6bf6b8b8dac8a4042d8c4ecf1cf21e1d197e0fe231c192122409eba656b'
    : 'f2870db902eaff8397442c912b69459980ac91f6f4b5ed827167b12cf7057930');
  const offset = legacy ? 6540 : 0;
  const slice = (a, b) => api.lines(a + offset, b + offset);
  const methods = [[16429,16430], [16463,16465], [16932,16934], [16941,16943],
                   [16975,16977], [16981,16990]].map(pair => slice(...pair)).join('\n');
  const polyfill = legacy ? api.lines(5266,5275) : '';
  if (legacy) assert.equal(polyfill, background.lines(4721,4730));
  return { legacy, methods, polyfill, expression: main.lines(2984).trim() };
}

function exercise(spec) {
  // This realm has standard Map without the new method. The host is unchanged.
  const code = `
    'use strict';
    delete Map.prototype.getOrInsertComputed;
    const has = Function.call.bind(Map.prototype.has);
    const get = Function.call.bind(Map.prototype.get);
    const set = Function.call.bind(Map.prototype.set);
    const aCallable = f => { if (typeof f !== 'function') throw new TypeError(); };
    const support = { ${spec.polyfill} };
    if (support.getOrInsertComputed) Map.prototype.getOrInsertComputed = support.getOrInsertComputed;
    const sent = [];
    class OptionalContentConfig { constructor(data) { this.layers = data; } }
    class Probe {
      messageHandler = {sendWithPromise(name) {
        sent.push(name);
        if (name === 'GetMetadata') return Promise.resolve([{Title:'Offline test'},null,false]);
        return Promise.resolve(null);
      }};
      ${spec.methods}
    }
    const next = new Probe();
    (async () => {
      await next.getPageLabels();
      const [,record] = await ${spec.expression};
      const same = await next.getMetadata() === record;
      await next.getOptionalContentConfig('display');
      await next.getOptionalContentConfig('display');
      return [record.info.Title, same, sent.join(',')];
    })()
  `;
  return runInNewContext(code, {}, { timeout: 1500 });
}

async function main() {
  if (process.argv.length !== 4) throw new Error('Usage: node replay.mjs PDF_EDITOR_ROOT PDFJS_DIST_ROOT');
  const spec = inputs(process.argv[2], process.argv[3]);
  let result;
  try {
    result = await exercise(spec);
  } catch (err) {
    if (spec.legacy || err.name !== 'TypeError' || !err.message.includes('getOrInsertComputed')) throw err;
    console.log('FAIL: modern metadata call:', err.message);
    return 1;
  }
  assert.equal(spec.legacy, true);
  assert.deepEqual(Array.from(result), ['Offline test', true,
    'GetPageLabels,GetViewerPreferences,GetMetadata,GetOptionalContentConfig']);
  console.log('PASS: legacy metadata, layer configuration and cache reuse');
  return 0;
}

try {
  process.exitCode = await main();
} catch (error) {
  console.error(error.message);
  process.exitCode = 2;
}
