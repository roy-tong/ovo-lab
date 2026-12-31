#!/usr/bin/env node
'use strict';

// Batch runner executing a compiled `ovo-verify-wasm` Node package against
// JSON tasks read from stdin. Used by scripts/three_way_conformance.py.

const fs = require('fs');
const path = require('path');

function argValue(flag) {
  const idx = process.argv.indexOf(flag);
  if (idx < 0 || idx + 1 >= process.argv.length) {
    throw new Error(`missing required argument ${flag}`);
  }
  return process.argv[idx + 1];
}

function main() {
  const pkgDir = path.resolve(argValue('--pkg-dir'));
  const entry = fs.existsSync(path.join(pkgDir, 'ovo_verify_wasm.js'))
    ? path.join(pkgDir, 'ovo_verify_wasm.js')
    : fs.readdirSync(pkgDir).find((name) => name.endsWith('.js') && !name.endsWith('.d.ts'));
  if (!entry) {
    throw new Error(`no wasm-bindgen JS entry found in ${pkgDir}`);
  }
  const wasm = require(path.isAbsolute(entry) ? entry : path.join(pkgDir, entry));
  const tasks = JSON.parse(fs.readFileSync(0, 'utf8'));
  const results = tasks.map((task) => {
    try {
      if (task.op === 'proof') {
        return { raw: wasm.verify_proof_json(task.payloadText || '{"files":{},"binary":{}}') };
      }
      if (task.op === 'bundle') {
        return { raw: wasm.verify_bundle_json(task.bundleText || '{}') };
      }
      if (task.op === 'validate') {
        const rawDoc = wasm.validate_document_json(task.docText || '{}', task.kind || '');
        // Build the outer envelope without round-tripping inner number literals:
        // validate results only carry strings, booleans and error arrays (no floats echoed).
        const parsed = JSON.parse(rawDoc);
        return {
          result: {
            file: task.fileName,
            kind: parsed.kind,
            ok: parsed.ok,
            errors: parsed.errors,
          },
        };
      }
      if (task.op === 'ledger') {
        return { raw: wasm.verify_ledger_json(task.inputText || '{}') };
      }
      if (task.op === 'usage') {
        return { raw: wasm.verify_execution_usage_json(task.inputText || '{}') };
      }
      return { error: `unknown op ${task.op}` };
    } catch (err) {
      return { error: err && err.message ? String(err.message) : String(err) };
    }
  });
  process.stdout.write(JSON.stringify(results));
}

main();
