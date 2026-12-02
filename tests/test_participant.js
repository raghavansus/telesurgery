// Run with node --test tests/test_participant.js (no browser dependencies).
const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const script = fs.readFileSync(`${__dirname}/../tools/participant.html`, 'utf8').match(/<script>([\s\S]*?)<\/script>/)[1];
const sample = (scene_version, age_s = 0) => ({scene_version, age_s, xtip: 42, wire: [[0,0,0],[0,0,42]]});

function participant(fetch) {
  const elements = {};
  const ctx = vm.createContext({fetch, document: {
    querySelectorAll: () => [],
    getElementById: id => elements[id] ??= {style: {}},
    createElement: () => ({getContext: () => ({createImageData: () => ({data: new Uint8ClampedArray(4)}), putImageData() {}})}),
  }, window: {addEventListener() {}}, ResizeObserver: class { observe() {} },
  requestAnimationFrame() {}, setInterval() {}, setTimeout() {}, AbortSignal, performance: {now: () => 0}});
  vm.runInContext(script.replace(/\n(?:loadScene\(\);\n)?(?:setInterval\(pollWire, 33\);|pollWire\(\);)\nrequestAnimationFrame\(drawFrame\);\s*$/, '\n'), ctx);
  vm.runInContext('sceneVersion = 10; lastSceneLoad = Date.now();', ctx);
  return {elements, run: code => vm.runInContext(code, ctx)};
}
const response = value => ({ok: true, json: async () => value});

test('never requests a second frame while the first request is in flight', async () => {
  let calls = 0;
  const pending = Promise.withResolvers();
  const p = participant(() => { calls++; return pending.promise; });
  const a = p.run('pollWire()');
  const b = p.run('pollWire()');
  assert.equal(calls, 1);
  pending.resolve(response(sample(10)));
  await Promise.all([a,b]);
});

test('holds the last matched frame on stale data or a geometry change', async () => {
  let data = sample(10);
  const p = participant(async () => response(data));
  await p.run('pollWire()');
  const last = p.run('wire');
  assert.equal(last[1][2], 42);
  data = {...sample(10, 2), wire: [[0,0,0],[0,0,99]]};
  await p.run('pollWire()');
  assert.equal(p.run('wire'), last);
  assert.match(p.elements.stext.textContent, /HOLD/);
  data = {...sample(11), wire: [[0,0,0],[0,0,77]]};
  await p.run('pollWire()');
  assert.equal(p.run('wire'), last);
  assert.notEqual(p.elements.stext.textContent, 'LIVE');
});

test('new detector frame moves continuously without extrapolating or restarting on duplicates', async () => {
  let data = {...sample(10), frame_time: 1};
  const p = participant(async () => response(data));
  await p.run('pollWire()');
  data = {...sample(10), frame_time: 1.66, wire: [[0,0,0],[0,0,24],[0,0,48]]};
  p.run('performance.now = () => 660');
  await p.run('pollWire()');
  assert.equal(p.run('displayWire(660).at(-1)[2]'), 42);
  const mid = p.run('displayWire(760).at(-1)[2]');
  assert.ok(mid > 42 && mid < 48);
  p.run('performance.now = () => 760');
  await p.run('pollWire()');
  assert.equal(p.run('displayWire(760).at(-1)[2]'), mid);
  assert.equal(p.run('displayWire(2000).at(-1)[2]'), 48);
});
