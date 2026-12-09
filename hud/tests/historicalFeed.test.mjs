import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  parseHistoricalFeed,
  historicalTiles,
  integrityLabel,
} from '../src/components/JarvisHud/panels/historicalFeed.ts';

function fixture() {
  return {
    schema_version: 2,
    as_of: '2026-12-08',
    generated_at: '2026-12-09T00:00:00Z',
    count: 1,
    coverage: {
      '1d': 1, '5d': 1, '1m': 1, '3m': 1, ytd: 1,
    },
    cap_cache_flags: [],
    symbols: [{
      ticker: 'NVDA',
      tier: 'CORE',
      sector: 'ai_semis',
      price: 180,
      cap: 4e12,
      cap_source: 'market_cap',
      enabled: true,
      history_ready: true,
      returns: {
        '1d': 2.5, '5d': 4, '1m': 8, '3m': 10, ytd: 30,
      },
      quality_flags: [],
      cap_quality_flags: [],
    }],
  };
}

function modern() {
  const p = fixture();

  p.required_session = p.as_of;
  p.benchmark_integrity_ok = true;
  p.integrity_coverage = 1;
  p.symbols[0].history_integrity_ok = true;

  return p;
}

function tile(p, period = '1d') {
  return historicalTiles(
    parseHistoricalFeed(p),
    period,
  )[0];
}

test('Phase 101 legacy compatibility', () => {
  const p = fixture();
  assert.equal(tile(p).pct, 2.5);
  assert.equal(integrityLabel(p), 'LEGACY FEED');
});

test('Phase 102 validated return', () => {
  const p = modern();
  assert.equal(tile(p).pct, 2.5);
  assert.equal(integrityLabel(p), 'INTEGRITY 1/1');
});

test('unsafe symbol suppresses price and return', () => {
  const p = modern();

  p.symbols[0].history_integrity_ok = false;
  p.symbols[0].history_integrity_reasons = [
    'history_binding_digest_mismatch',
  ];

  const result = tile(p);

  assert.equal(result.pct, null);
  assert.equal(result.price, undefined);
  assert.equal(result.cap, 4e12);

  assert.ok(result.qualityFlags.includes(
    'history_binding_digest_mismatch'
  ));
});

test('unsafe benchmark suppresses return', () => {
  const p = modern();
  p.benchmark_integrity_ok = false;

  assert.equal(tile(p).pct, null);
  assert.equal(tile(p).price, 180);
});

test('missing modern symbol receipt fails closed', () => {
  const p = modern();
  delete p.symbols[0].history_integrity_ok;
  assert.equal(tile(p).pct, null);
});

test('missing modern benchmark flag fails closed', () => {
  const p = modern();
  delete p.benchmark_integrity_ok;
  assert.equal(tile(p).pct, null);
});

test('session mismatch suppresses returns', () => {
  const p = modern();
  p.required_session = '2026-12-09';
  assert.equal(tile(p).pct, null);
});

test('null benchmark session suppresses returns', () => {
  const p = modern();
  p.as_of = null;
  assert.equal(tile(p).pct, null);
});

test('null return is preserved', () => {
  const p = modern();
  p.symbols[0].returns['1d'] = null;
  assert.equal(tile(p).pct, null);
});

test('all period values are preserved', () => {
  const p = modern();

  for (const period of [
    '1d', '5d', '1m', '3m', 'ytd',
  ]) {
    assert.equal(
      tile(p, period).pct,
      p.symbols[0].returns[period],
    );
  }
});

test('missing capitalization remains unavailable', () => {
  const p = modern();
  p.symbols[0].cap = null;
  assert.equal(tile(p).cap, 0);
});

test('malformed return is rejected', () => {
  const p = modern();
  p.symbols[0].returns['1d'] = '2.5';
  assert.throws(() => parseHistoricalFeed(p));
});

test('duplicate symbol is rejected', () => {
  const p = modern();
  p.symbols.push({...p.symbols[0]});
  assert.throws(() => parseHistoricalFeed(p));
});

test('wrong schema is rejected', () => {
  const p = modern();
  p.schema_version = 3;
  assert.throws(() => parseHistoricalFeed(p));
});
