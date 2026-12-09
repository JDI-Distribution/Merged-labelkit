const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function progress(clock = { now: 0 }) {
  const context = vm.createContext({ Date: class extends Date { static now() { return clock.now; } } });
  context.window = context;
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../frontend/dist/assets/js/generation-progress.js'), 'utf8'), context);
  return context.LabelKitGenerationProgress;
}

test('phase counters use completed OCR pages and exclude the rendering page still in progress', () => {
  const parse = progress().phaseFromDetail;
  assert.equal(parse('Scanning labels: 21 of 200 pages OCR\'d...').completed, 21);
  assert.equal(parse('Scanning labels: 21 of 200 pages OCR\'d...').total, 200);
  assert.equal(parse('Rendering page 10 of 200 — 9 matched so far...').completed, 9);
  const assembly = parse('Assembling documents: 93 of 100 shipping pages checked — 93 saved orders reused; 0 newly generated.');
  assert.equal(assembly.completed, 93);
  assert.equal(assembly.total, 100);
  assert.equal(assembly.unit, 'shipping pages checked');
  assert.equal(parse('Reading XML file 1 of 2...').step, 1);
  assert.equal(parse('Preparing 200 shipping-label pages against 300 XML cartons...').step, 2);
  assert.equal(parse('Saving 600 output pages...').step, 4);
  assert.equal(parse('Preparing downloads and preview for 600 output pages...').step, 4);
  assert.equal(parse('Generation complete. Downloading your files...').step, 5);
  assert.equal(parse('Connection interrupted. Checking this same job again.'), null);
  assert.equal(parse('Reading XML file 1 of 2...').total, undefined);
});

test('job polling continues beyond both ten and fifteen minutes until actual completion', async () => {
  const clock = { now: 0 }, updates = [];
  let calls = 0;
  const result = await progress(clock).waitForJob('same-job', {
    getStatus: async id => {
      assert.equal(id, 'same-job');
      clock.now += 20 * 60 * 1000;
      return ++calls < 4 ? { status: 'processing', detail: `Scanning ${calls} of 4` } : { status: 'complete' };
    },
    onUpdate: data => updates.push(data),
    sleep: async () => {},
  });
  assert.equal(result.status, 'complete');
  assert.equal(calls, 4);
  assert.equal(updates.length, 4);
});

test('partial and waiting-for-match responses return without errors or endless polling', async () => {
  for (const status of ['partial', 'needs_matching']) {
    const result = await progress().waitForJob('pending-job', {
      getStatus: async () => ({ status }), onUpdate: () => {},
      sleep: async () => assert.fail('Pending matching needs user input, not automatic resubmission.'),
    });
    assert.equal(result.status, status);
  }
});

test('transient network and server failures recheck the existing job without resubmission', async () => {
  const ids = [], delays = [], updates = [];
  await progress().waitForJob('original-id', {
    getStatus: async id => {
      ids.push(id);
      if (ids.length === 1) throw Object.assign(new Error('Gateway timeout'), { status: 504 });
      if (ids.length === 2) throw new TypeError('Network unavailable');
      return { status: 'complete' };
    },
    onUpdate: data => updates.push(data.detail),
    sleep: async ms => delays.push(ms),
  });
  assert.deepEqual(ids, ['original-id', 'original-id', 'original-id']);
  assert.deepEqual(delays, [2000, 2000]);
  assert.match(updates[0], /same job/);
});

test('an actual worker failure stops polling and retains the matching report', async () => {
  const report = { rows: [{ status: 'unmatched' }] };
  let calls = 0;
  await assert.rejects(progress().waitForJob('failed-job', {
    getStatus: async () => { calls++; return { status: 'error', detail: 'Unmatched shipping label', report }; },
    onUpdate: () => {}, sleep: async () => {},
  }), error => error.jobFailed === true && error.report === report && error.message === 'Unmatched shipping label');
  assert.equal(calls, 1);
});

test('authentication failures and missing jobs remain explicit interruptions', async () => {
  for (const status of [401, 403, 404]) {
    const error = Object.assign(new Error(`HTTP ${status}`), { status });
    await assert.rejects(progress().waitForJob('missing-job', {
      getStatus: async () => { throw error; }, onUpdate: () => {},
      sleep: async () => { assert.fail('A terminal lookup error must not be silently retried.'); },
    }), actual => actual === error && !actual.jobFailed);
  }
});
