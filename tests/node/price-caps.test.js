const test = require("node:test");
const assert = require("node:assert/strict");
const { activeCap, difference, stationKinds } = require("../../price-caps");

const valid = {
  status: "active", source: "1070746357198643200", published_on: "2027-01-05",
  valid_from: "2027-01-06T12:00:00+01:00", valid_until: "2027-01-07T12:00:00+01:00",
  standard: { e5: 187, e10: 181, diesel: 177 }, motorway: { e5: 222, e10: 216, diesel: 212 },
};
const start = Date.parse(valid.valid_from);
const end = Date.parse(valid.valid_until);

test("only the production source within its lease can activate a cap", () => {
  assert.equal(activeCap(valid, start - 1), null);
  assert.ok(activeCap(valid, start));
  assert.ok(activeCap(valid, end - 1));
  assert.equal(activeCap(valid, end), null);
  for (const change of [
    { status: "test" }, { status: "unavailable" }, { test: true }, { source: "unknown" },
    { published_on: "2027-01-04" }, { published_on: "2027-01-06" },
    { published_on: null }, { published_on: "2026-12-29" },
    { valid_from: "2027-01-06T12:00:00+02:00" }, { valid_from: "2027-01-06T11:00:00+01:00" },
    { valid_until: "2027-01-08T12:00:00+01:00" }, { valid_until: null },
    { standard: { ...valid.standard, diesel: "177" } },
    { motorway: { ...valid.motorway, e5: 221 } },
    { standard: { ...valid.standard, diesel: 49 }, motorway: { ...valid.motorway, diesel: 84 } },
    { standard: { ...valid.standard, diesel: 466 }, motorway: { ...valid.motorway, diesel: 501 } },
    { standard: { ...valid.standard, diesel: 175.5 }, motorway: { ...valid.motorway, diesel: 210.5 } },
    { standard: { ...valid.standard, test: false } }, { motorway: null },
  ]) assert.equal(activeCap({ ...valid, ...change }, start), null, JSON.stringify(change));
});

test("Berlin local noon and weekday checks survive the March clock change", () => {
  const easter = { ...valid, published_on: "2027-03-25",
    valid_from: "2027-03-27T12:00:00+01:00", valid_until: "2027-03-28T12:00:00+02:00" };
  assert.ok(activeCap(easter, Date.parse(easter.valid_from)));
  assert.equal(activeCap(easter, Date.parse(easter.valid_until)), null);
  const extended = { ...easter, valid_until: "2027-03-29T12:00:00+02:00" };
  assert.ok(activeCap(extended, Date.parse(easter.valid_until)));
  assert.equal(activeCap(extended, Date.parse(easter.valid_until) - 1), null);
  assert.equal(activeCap({ ...easter, valid_until: "2027-03-28T12:00:00+01:00" }, Date.parse(easter.valid_from)), null);
  const sunday = { ...extended, published_on: "2027-03-27", valid_from: "2027-03-28T12:00:00+02:00" };
  assert.equal(activeCap(sunday, Date.parse(sunday.valid_from)), null);
});

test("last lease stops at midnight, with no carryover into May", () => {
  const finalDay = { ...valid, published_on: "2027-04-29",
    valid_from: "2027-04-30T12:00:00+02:00", valid_until: "2027-05-01T00:00:00+02:00" };
  assert.ok(activeCap(finalDay, Date.parse(finalDay.valid_until) - 1));
  assert.equal(activeCap(finalDay, Date.parse(finalDay.valid_until)), null);
  assert.equal(activeCap({ ...finalDay, valid_until: "2027-05-01T12:00:00+02:00" }, Date.parse(finalDay.valid_from)), null);
});

test("unknown, ambiguous or malformed station IDs never default to standard", () => {
  const id = "a0000000-1111-2222-3333-444444444444";
  const other = "b0000000-1111-2222-3333-444444444444";
  const registry = { version: 1, standard: [id], motorway: [other] };
  assert.equal(stationKinds(registry).get(id), "standard");
  assert.equal(stationKinds(registry).get(other), "motorway");
  assert.equal(stationKinds(registry).get("missing"), undefined);
  assert.equal(stationKinds({ ...registry, version: 2 }), null);
  assert.equal(stationKinds({ ...registry, motorway: [id.toUpperCase()] }), null);
  assert.equal(stationKinds({ ...registry, standard: ["malformed"] }), null);
});

test("comparisons preserve 0.1 ct/l and reject unavailable or malformed prices", () => {
  assert.deepEqual(difference(1.799, 180), { state: "below", label: "0,1 ct/l darunter" });
  assert.deepEqual(difference(1.8, 180), { state: "equal", label: "Am Limit" });
  assert.deepEqual(difference(1.801, 180), { state: "above", label: "0,1 ct/l darüber" });
  for (const price of ["1.99", false, null, NaN, -1, 0, 1.7777]) assert.equal(difference(price, 180), null);
});
