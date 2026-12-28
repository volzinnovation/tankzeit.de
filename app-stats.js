(() => {
  const profileType = "berlin_day_hourly_v1";
  const fuelLabels = { diesel: "Diesel", e10: "Super E10", e5: "Super E5" };
  const idPattern = /^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
  const zone = "Europe/Berlin";
  const dateFormatter = new Intl.DateTimeFormat("sv-SE", { timeZone: zone });
  const hourFormatter = new Intl.DateTimeFormat("en-GB", {
    timeZone: zone, hour: "2-digit", hourCycle: "h23",
  });
  const dayMs = 86400000;
  const hoursByDay = new Map();

  function yesterday(now = Date.now()) {
    // Subtract a calendar day from the Berlin date, not 24 hours from the instant.
    const today = Date.parse(dateFormatter.format(now) + "T00:00:00Z");
    return new Date(today - dayMs).toISOString().slice(0, 10);
  }

  function clockHours(day) {
    if (!hoursByDay.has(day)) {
      const hours = new Set();
      const utc = Date.parse(day + "T00:00:00Z");
      // The spring switch skips 02. The two autumn 02 hours share one weighted mean.
      for (let h = -2; h <= 23; h++) {
        const instant = utc + h * 3600000;
        if (dateFormatter.format(instant) === day) hours.add(Number(hourFormatter.format(instant)));
      }
      hoursByDay.set(day, [...hours]);
    }
    return hoursByDay.get(day);
  }

  function ranges(hours) {
    const groups = [];
    for (const hour of hours) {
      const last = groups[groups.length - 1];
      if (last && last[1] === hour) last[1]++;
      else groups.push([hour, hour + 1]);
    }
    return groups.map(([start, end]) => `${start}–${end} Uhr`).join(", ");
  }

  function profile(data, day) {
    const hours = clockHours(day);
    const rows = data?.hourly;
    if (!Array.isArray(rows) || rows.length !== hours.length ||
        !rows.every((row, i) => row?.hour === hours[i] && Number.isFinite(row.average_price) &&
          row.average_price >= 0.5 && row.average_price <= 5)) return null;
    const values = rows.map((row) => row.average_price);
    const minimum = Math.min(...values);
    const best = hours.filter((_, i) => values[i] === minimum);
    // Fail closed on conflicting metadata. Never use rounded deltas or the old text field.
    if (!Array.isArray(data.besthours) || best.length !== data.besthours.length ||
        !best.every((hour, i) => data.besthours[i] === hour)) return null;
    return {
      day, rows, minimum, maximum: Math.max(...values), best,
      text: best.length === hours.length ? "Ganztägig gleich" : ranges(best),
    };
  }

  function stationProfile(data, id, fuel, now) {
    const day = yesterday(now);
    if (!idPattern.test(id) || !Object.hasOwn(fuelLabels, fuel) ||
        data?.station_id !== id.toLowerCase() || data.fuel !== fuel ||
        data.profile_type !== profileType || data.analysis_days !== 1 ||
        data.analysis_start !== day || data.analysis_end !== day ||
        ![data.daily_average, data.minabs, data.maxabs].every(Number.isFinite) ||
        data.minabs < 0.5 || data.maxabs > 5 || data.minabs > data.daily_average ||
        data.daily_average > data.maxabs || !Array.isArray(data.hourly) ||
        !data.hourly.every((row) => Number.isFinite(row?.price) &&
          row.average_price >= data.minabs && row.average_price <= data.maxabs)) return null;
    return profile(data, day);
  }

  function marketProfile(data, fuel, now, day = yesterday(now)) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(day) || day > yesterday(now) ||
        !Number.isFinite(Date.parse(day)) || new Date(day).toISOString().slice(0, 10) !== day) return null;
    const report = data?.fuels?.[fuel];
    if (data?.profile_type !== profileType || data.status !== "available" ||
        data.analysis_date !== day || typeof data.generated_at !== "string" ||
        !Number.isFinite(Date.parse(data.generated_at)) ||
        !Object.keys(fuelLabels).every((key) => Number.isInteger(data.fuels?.[key]?.station_count) &&
          data.fuels[key].station_count > 0 && profile(data.fuels[key], day))) return null;
    const result = profile(report, day);
    return result && { ...result, count: report.station_count };
  }

  function formatPrice(value) {
    return value.toFixed(3).replace(".", ",") + " €/l";
  }

  function formatDay(day) {
    return new Intl.DateTimeFormat("de-DE", {
      day: "numeric", month: "long", year: "numeric", timeZone: "UTC",
    }).format(Date.parse(day));
  }

  async function loadStation(id, fuel) {
    if (!idPattern.test(id) || !Object.hasOwn(fuelLabels, fuel)) return null;
    const base = window.TankzeitWebConfig?.dataBase || "data2/";
    try {
      const url = `${base}${id.toLowerCase().replaceAll("-", "/")}/${fuel}.json`;
      const response = await fetch(url, { cache: "no-store" });
      return response.ok ? stationProfile(await response.json(), id, fuel) : null;
    } catch {
      return null;
    }
  }

  // Expire yesterday's labels at Berlin midnight even when a page remains open.
  function watchDay(update) {
    let day = yesterday();
    let timer;
    function check() {
      clearTimeout(timer);
      const next = yesterday();
      if (day !== next) {
        day = next;
        update();
      }
      const utc = Date.parse(day) + 2 * dayMs;
      const midnight = utc - Number(hourFormatter.format(utc)) * 3600000;
      timer = setTimeout(check, Math.max(100, midnight - Date.now()));
    }
    document.addEventListener("visibilitychange", check);
    window.addEventListener("pageshow", check);
    check();
  }

  const api = { fuelLabels, idPattern, yesterday, stationProfile, marketProfile, formatDay,
    formatPrice, ranges, loadStation, watchDay };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.TankzeitStats = api;
})();
