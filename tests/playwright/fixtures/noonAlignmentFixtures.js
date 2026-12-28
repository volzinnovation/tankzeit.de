const stationId = "a0000000-1111-2222-3333-444444444444";
const stationIdPath = stationId.split("-").join("/");
const profileType = "berlin_day_hourly_v1";
const day = "2027-01-05";

function stationStatsFixture(fuel, id = stationId, date = day, cheapest = 18) {
  const hour = fuel === "e10" ? cheapest : fuel === "diesel" ? 20 : 6;
  const price = fuel === "e10" ? 1.779 : fuel === "diesel" ? 1.687 : 1.829;
  return {
    profile_type: profileType, station_id: id, fuel, analysis_days: 1,
    analysis_start: date, analysis_end: date, besthours: [hour],
    daily_average: price + 0.04, minabs: price, maxabs: price + 0.1,
    hourly: Array.from({ length: 24 }, (_, i) => ({
      hour: i, average_price: i === hour ? price :
        price + [55,47,45,51,58,66,79,73,55,49,39,41,46,43,32,28,21,17,12,16,19,32,54,59][i] / 1000,
      price: 0,
    })),
  };
}

function marketFixture(date = day) {
  return {
    profile_type: profileType, analysis_date: date, status: "available",
    generated_at: `${date}T23:59:59+01:00`,
    fuels: Object.fromEntries(["diesel", "e10", "e5"].map((fuel) => {
      const { hourly, besthours } = stationStatsFixture(fuel);
      return [fuel, { hourly, besthours, station_count: 12345 }];
    })),
  };
}

const nearbyStationsResponse = {
  ok: true, status: "ok", stations: [{
    id: stationId, name: "Stadtpark", brand: "TEST", street: "Testweg", houseNumber: "1",
    place: "Berlin", lat: 52.52, lng: 13.405, dist: 1.2, isOpen: true,
    diesel: 1.95, e10: 1.85, e5: 1.9,
  }],
};
module.exports = { stationId, stationIdPath, stationStatsFixture, marketFixture, nearbyStationsResponse };
