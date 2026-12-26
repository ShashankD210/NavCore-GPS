'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const core = require('../navcore-core.js');

test('validates geographic coordinate bounds', () => {
  assert.equal(core.validCoordinate(19.07,72.87), true);
  assert.equal(core.validCoordinate(91,0), false);
  assert.equal(core.validCoordinate(0,181), false);
  assert.equal(core.validCoordinate(NaN,0), false);
});

test('calculates zero and positive great-circle distances', () => {
  assert.equal(core.haversineKm(19,72,19,72), 0);
  assert.ok(core.haversineKm(19,72,20,72) > 100);
});

test('finds nearest point on a route and detects deviation', () => {
  const route = [[19,72],[19.01,72],[19.02,72]];
  const nearest = core.nearestRoutePoint(19.009,72.0001,route);
  assert.equal(nearest.index,1);
  assert.equal(core.isOffRoute(19.009,72.0001,route,0.05),false);
  assert.equal(core.isOffRoute(19.009,72.01,route,0.05),true);
});

test('normalizes up to three valid OSRM alternatives', () => {
  const valid = {distance:1000,duration:120,geometry:{coordinates:[[72,19],[72.1,19.1]]}};
  const invalid = {distance:-1,duration:120,geometry:{coordinates:[]}};
  assert.deepEqual(core.normalizeRoutes([valid,invalid,valid,valid,valid]),[valid,valid,valid]);
  assert.deepEqual(core.routeSummary(valid),{distanceKm:1,durationMinutes:2});
});
