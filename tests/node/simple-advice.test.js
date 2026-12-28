const test = require("node:test");
const assert = require("node:assert/strict");
const stats = require("../../app-stats.js");
const { stationId, stationStatsFixture, marketFixture } = require("../playwright/fixtures/noonAlignmentFixtures");

const now = Date.parse("2027-01-06T14:30:00+01:00");
const valid = stationStatsFixture("e10");
const profile = (data) => stats.stationProfile(data, stationId, "e10", now);

for (const zone of ["UTC", "Europe/Berlin", "Asia/Tokyo", "America/Los_Angeles", "America/New_York", "Pacific/Honolulu"]) {
  test(zone + " follows Berlin midnight and both clock changes", () => {
    const original = process.env.TZ;
    try {
      process.env.TZ = zone;
      assert.equal(stats.yesterday(Date.parse("2027-01-05T23:00:00Z")), "2027-01-05");
      assert.equal(stats.yesterday(Date.parse("2027-01-05T22:59:59Z")), "2027-01-04");
      assert.equal(stats.yesterday(Date.parse("2027-03-29T00:01:00+02:00")), "2027-03-28");
      assert.equal(stats.yesterday(Date.parse("2027-10-31T23:59:00+01:00")), "2027-10-30");
    } finally {
      if (original === undefined) delete process.env.TZ;
      else process.env.TZ = original;
    }
  });
}

test("actual hourly averages win over old labels, rounded deltas and instantaneous lows", () => {
  const data = structuredClone(valid);
  data.text = "11 Uhr";
  data.minabs = 1.5;
  data.summary = { min_time_text: "11:00" };
  data.hourly[11].price = -0.5;
  data.hourly[11].average_price = 1.779000001;
  assert.equal(profile(data).text, "18–19 Uhr");
  assert.equal(profile(data).minimum, 1.779);
  data.hourly[19].average_price = 1.779;
  data.hourly[23].average_price = 1.779;
  data.besthours = [18, 19, 23];
  assert.equal(profile(data).text, "18–20 Uhr, 23–24 Uhr");
  for (const row of data.hourly) row.average_price = 1.77;
  data.besthours = data.hourly.map((row) => row.hour);
  assert.equal(profile(data).text, "Ganztägig gleich");
});

test("wrong identity, mismatched days, invalid, partial or legacy data have no recommendation", () => {
  for (const change of [
    { station_id: undefined }, { fuel: "diesel" }, { analysis_days: 7 }, { analysis_end: "2027-01-04" },
    { daily_average: undefined }, { minabs: null },
    { hourly: valid.hourly.map(({ price, ...row }) => row) },
    { profile_type: undefined }, { besthours: [11] }, { hourly: valid.hourly.slice(1) },
    { hourly: [...valid.hourly, valid.hourly[0]] }, { hourly: [{ hour: 0, average_price: null }, ...valid.hourly.slice(1)] },
    { hourly: [{ hour: 0, average_price: 0 }, ...valid.hourly.slice(1)] },
  ]) assert.equal(profile({ ...valid, ...change }), null);
  assert.equal(profile({ besthours: [11], text: "11 Uhr" }), null);
  assert.equal(stats.stationProfile(valid, stationId, "e10", now + 86400000), null);
});

test("Berlin spring gap and autumn weighted hour", () => {
  const spring = stationStatsFixture("e10", stationId, "2027-03-28");
  const next = Date.parse("2027-03-29T00:01:00+02:00");
  assert.equal(stats.stationProfile(spring, stationId, "e10", next), null);
  spring.hourly.splice(2, 1);
  assert.equal(stats.stationProfile(spring, stationId, "e10", next).text, "18–19 Uhr");
  const autumn = stationStatsFixture("e10", stationId, "2027-10-31");
  assert.ok(stats.stationProfile(autumn, stationId, "e10", Date.parse("2027-11-01T10:00:00Z")));
});

test("daily statistics require the requested date and an available complete cohort", () => {
  const data = marketFixture();
  assert.equal(stats.marketProfile(data, "diesel", now).text, "20–21 Uhr");
  assert.equal(stats.marketProfile(data, "e5", now).text, "6–7 Uhr");
  assert.equal(stats.marketProfile(data, "e5", now, "2027-01-04"), null);
  assert.equal(stats.marketProfile({ ...data, status: "unavailable" }, "e5", now), null);
  assert.equal(stats.marketProfile({ ...data, generated_at: undefined }, "diesel", now), null);
  data.fuels.e5.station_count = 0;
  assert.equal(stats.marketProfile(data, "e5", now), null);
});
