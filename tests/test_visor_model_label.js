// SPDX-License-Identifier: AGPL-3.0-or-later
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

test('Ollama tags prove installation, not model readiness', () => {
  const html = fs.readFileSync(path.join(__dirname, '..', 'visor.html'), 'utf8');
  const label = html.match(/\$\('#side-model'\)\.textContent=([^;]+);/);
  assert.ok(label, 'missing model label expression');
  const render = Function('d', 'return ' + label[1]);
  const data = ollama => ({health: {ollama}});
  assert.equal(render(data({online:true, models:['qwen2.5:3b'], resident:[]})),
    'Qwen instalado · carga no verificada');
  assert.equal(render(data({online:true, models:['different-model']})), 'Ollama local');
  assert.equal(render(data({online:false, models:[]})), 'Ollama local');
  assert.equal(render(data({})), 'Ollama local');
});
