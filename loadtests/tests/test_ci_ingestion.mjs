// Runs the actual k6 script against in-memory k6 module doubles, not a network.
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import vm from 'node:vm';

const script = readFileSync(new URL('../ingestion.js', import.meta.url), 'utf8');

async function fixture(profile, ci = true, target = 'http://127.0.0.1:8080') {
  const counters = new Map();
  const posts = [];
  const logs = [];
  const execution = { scenario: { iterationInTest: 0 } };
  class Counter {
    constructor(name) { this.name = name; counters.set(name, []); }
    add(value) { counters.get(this.name).push(value); }
  }
  const context = vm.createContext({
    __ENV: { PROFILE: profile, RUN_ID: 'test-ci', TARGET: target,
      CONFIRM_AUTHORIZED: 'YES', TELEMETRY_SIMULATED_TOKEN: 'a'.repeat(32),
      CI_ACK_IDS: ci ? '1' : '0' },
    console: { log: value => logs.push(value) },
  });
  const exports = {
    'k6/http': { default: {
      get: () => ({status: 200, json: () => ({origin: 'simulated'})}),
      post: (url, body) => {
        posts.push({url, body});
        return {status: 202, json: () => ({origin: 'simulated', queued: 1, duplicates: 0})};
      },
    } },
    k6: { check: () => {} },
    'k6/execution': { default: execution },
    'k6/crypto': { default: { sha256: text => createHash('sha256').update(text).digest('hex') } },
    'k6/metrics': { Counter, Rate: Counter },
  };
  const mod = new vm.SourceTextModule(script, {context});
  await mod.link(name => new vm.SyntheticModule(Object.keys(exports[name]), function () {
    for (const [key, value] of Object.entries(exports[name])) this.setExport(key, value);
  }, {context}));
  await mod.evaluate();
  const data = mod.namespace.setup();
  return { counters, posts, logs, options: mod.namespace.options, invoke(index) {
    execution.scenario.iterationInTest = index;
    mod.namespace.default(data);
  } };
}

for (const [profile, budget] of [['smoke', 100], ['small', 1000], ['medium', 10000]]) {
  test(`${profile} never submits at or beyond the CI budget`, async () => {
    const f = await fixture(profile);
    f.invoke(budget - 1);
    f.invoke(budget);
    f.invoke(budget + 1);
    assert.equal(f.posts.length, 1);
    assert.deepEqual(f.counters.get('ingest_sent'), [0, 1]);
    assert.deepEqual(f.counters.get('ingest_scheduler_boundary_skips'), [0, 1, 1]);
    assert.equal(f.counters.get('ingest_acceptance').length, 1);
    assert.equal(f.logs.filter(value => value.startsWith('BENCH_ACK_ID=')).length, 1);
    assert.equal(f.options.thresholds['http_reqs{operation:ingest}'][0], 'count==' + budget);
    assert.equal(f.options.thresholds.ingest_scheduler_boundary_skips[0], 'count<=1');
  });
}

test('ordinary CLI profile behavior is unchanged', async () => {
  const f = await fixture('small', false);
  f.invoke(1000);
  assert.equal(f.posts.length, 1);
  assert.equal(f.options.thresholds.ingest_sent, undefined);
});

test('CI still rejects remote targets and unbounded profiles', async () => {
  await assert.rejects(fixture('small', true, 'https://example.invalid'), /local bounded/);
  await assert.rejects(fixture('burst500k'), /local bounded/);
});
