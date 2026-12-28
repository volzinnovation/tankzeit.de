(function () {
  const endpoint = "https://live-eu.woladen.de/v1/fuel/price-caps";
  const firstCap = Date.parse("2027-01-06T12:00:00+01:00");
  const sunset = Date.parse("2027-05-01T00:00:00+02:00");
  const maxAge = 5 * 60 * 1000;
  const day = 86400000;
  const fuels = ["e5", "e10", "diesel"];
  const berlin = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Europe/Berlin", hour: "2-digit", hourCycle: "h23",
  });

  function calendarDay(value) {
    if (typeof value !== "string" || !/^2027-\d\d-\d\d$/.test(value)) return NaN;
    const time = Date.parse(value + "T00:00:00Z");
    return Number.isFinite(time) && new Date(time).toISOString().startsWith(value)
      ? time : NaN;
  }

  function noon(value) {
    if (typeof value !== "string" || !/T12:00:00\+0[12]:00$/.test(value)) return NaN;
    if (!Number.isFinite(calendarDay(value.slice(0, 10)))) return NaN;
    const time = Date.parse(value);
    // Verify the supplied offset against Berlin time, including the March DST change.
    return Number.isFinite(time) && berlin.format(time) === "12" ? time : NaN;
  }

  function activeCap(data, now) {
    if (data?.status !== "active" || data.source !== "1070746357198643200" ||
        Object.keys(data).length !== 7 || now < firstCap || now >= sunset) return null;
    const from = noon(data.valid_from);
    const until = data.valid_until === "2027-05-01T00:00:00+02:00"
      ? sunset : noon(data.valid_until);
    if (!(firstCap <= from && from <= now && now < until && until <= sunset)) return null;
    // The proxy renews the lease by the next local noon, even on weekends.
    if (until - now > day || (until === sunset && now < sunset - day / 2)) return null;
    if (Number(berlin.format(now)) < 12 && until - now > day / 2) return null;
    const published = calendarDay(data.published_on);
    const delay = calendarDay(data.valid_from.slice(0, 10)) - published;
    if (published < calendarDay("2027-01-05") || ![day, 2 * day].includes(delay) ||
        [0, 6].includes(new Date(published).getUTCDay())) return null;
    for (const kind of ["standard", "motorway"]) {
      if (!data[kind] || Object.keys(data[kind]).length !== fuels.length) return null;
      for (const fuel of fuels) {
        const cents = data[kind][fuel];
        if (!Number.isInteger(cents) || cents < 50 || cents > 500) return null;
      }
    }
    if (fuels.some((fuel) => data.motorway[fuel] !== data.standard[fuel] + 35)) return null;
    return { from, until, standard: data.standard, motorway: data.motorway };
  }

  function stationKinds(data) {
    if (data?.version !== 1) return null;
    const kinds = new Map();
    for (const kind of ["standard", "motorway"]) {
      if (!Array.isArray(data[kind])) return null;
      for (const id of data[kind]) {
        if (typeof id !== "string" ||
            !/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id) ||
            kinds.has(id.toLowerCase())) return null;
        kinds.set(id.toLowerCase(), kind);
      }
    }
    return kinds;
  }

  function difference(price, cents) {
    // Compare in thousandths of a euro, retaining the last digit on the pump.
    if (!Number.isFinite(price) || price <= 0 || !Number.isInteger(cents)) return null;
    const mills = Math.round(price * 1000);
    if (!Number.isSafeInteger(mills) || mills / 1000 !== price) return null;
    const delta = mills - cents * 10;
    if (delta === 0) return { state: "equal", label: "Am Limit" };
    const amount = (Math.abs(delta) / 10).toFixed(1).replace(".", ",");
    return delta > 0
      ? { state: "above", label: amount + " ct/l darüber" }
      : { state: "below", label: amount + " ct/l darunter" };
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { activeCap, stationKinds, difference };
    return;
  }

  const summary = document.getElementById("price-cap-summary");
  const reload = document.getElementById("price-cap-refresh");
  let kinds;
  let prices = [];
  let pricesAt = 0;
  let refreshTimer;
  let clearTimer;
  let sequence = 0;

  function formatLimit(cents) {
    return (cents / 100).toFixed(2).replace(".", ",") + " €/l";
  }

  function clear() {
    clearTimeout(clearTimer);
    if (summary) {
      summary.hidden = true;
      summary.querySelectorAll("[data-cap], #price-cap-since").forEach((el) => {
        el.textContent = "";
      });
    }
    document.querySelectorAll(".price-cap-comparison").forEach((el) => el.remove());
    document.querySelectorAll(".price-cap-exceeded").forEach((row) =>
      row.classList.remove("price-cap-exceeded"),
    );
  }

  function render(cap, requestedAt) {
    clear();
    const now = Date.now();
    const expires = Math.min(cap.until, requestedAt + maxAge);
    if (requestedAt < cap.from || requestedAt > now || now >= expires) return;
    if (summary) {
      summary.querySelectorAll("[data-cap]").forEach((el) => {
        const [kind, fuel] = el.dataset.cap.split(".");
        el.textContent = formatLimit(cap[kind][fuel]);
      });
      const date = new Intl.DateTimeFormat("de-DE", {
        timeZone: "Europe/Berlin", day: "numeric", month: "long", year: "numeric",
      }).format(cap.from);
      document.getElementById("price-cap-since").textContent =
        "Bundesweit gültig seit " + date + ", 12 Uhr.";
      summary.hidden = false;
      clearTimer = setTimeout(clear, expires - now);
      return;
    }
    const compareUntil = Math.min(expires, pricesAt + maxAge);
    if (!kinds || pricesAt < cap.from || pricesAt > now || now >= compareUntil) return;
    for (const { cell, id, fuel, price } of prices) {
      if (typeof id !== "string") continue;
      const kind = kinds.get(id.toLowerCase());
      if (!cell?.isConnected || !kind || !fuels.includes(fuel)) continue;
      const limit = cap[kind][fuel];
      const result = difference(price, limit);
      if (!result) continue;
      const line = document.createElement("span");
      line.className = "price-cap-comparison " + result.state;
      const label = document.createElement("span");
      label.textContent = "Höchstpreis " + formatLimit(limit);
      const delta = document.createElement("strong");
      if (result.state === "above") {
        cell.closest("tr").classList.add("price-cap-exceeded");
        const warning = document.createElement("span");
        warning.setAttribute("aria-hidden", "true");
        warning.textContent = "⚠︎ ";
        delta.append(warning);
      }
      delta.append(result.label);
      line.append(label, delta);
      cell.append(line);
    }
    clearTimer = setTimeout(clear, compareUntil - now);
  }

  async function getJson(url) {
    const response = await fetch(url, {
      cache: "no-store", credentials: "omit", referrerPolicy: "no-referrer",
      redirect: "error", signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) throw new Error("Höchstpreise nicht verfügbar");
    return response.json();
  }

  async function refresh() {
    clearTimeout(refreshTimer);
    const current = ++sequence;
    const start = Date.now();
    if (document.hidden || start >= sunset || (!summary && !prices.length)) {
      clear();
      if (reload) reload.hidden = true;
      return;
    }
    if (start < firstCap) {
      clear();
      refreshTimer = setTimeout(refresh, Math.min(firstCap - start, day));
      return;
    }
    if (reload) reload.hidden = false;
    if (!summary && start >= pricesAt + maxAge) {
      clear();
      return;
    }
    let next = start + 4 * 60 * 1000;
    try {
      const cap = activeCap(await getJson(endpoint), Date.now());
      if (current !== sequence) return;
      if (!cap) return clear();
      next = Math.min(next, cap.until);
      if (!summary && !kinds) {
        const catalog = await getJson("/data/price-cap-stations.json");
        if (current !== sequence) return;
        kinds = stationKinds(catalog);
      }
      render(cap, start);
    } catch {
      if (current === sequence) clear();
    } finally {
      if (current === sequence) refreshTimer = setTimeout(refresh, Math.max(0, next - Date.now()));
    }
  }

  window.TankzeitPriceCaps = {
    setPrices(rows, requestedAt) {
      clear();
      prices = rows;
      pricesAt = requestedAt;
      refresh();
    },
  };
  document.addEventListener("visibilitychange", refresh);
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) refresh();
  });
  if (summary) refresh();
})();
