(() => {
  const stats = window.TankzeitStats;
  const config = window.TankzeitWebConfig || {};
  const params = new URLSearchParams(location.search);
  const el = (id) => document.getElementById(id);
  const stationPage = document.body.dataset.view === "station";
  const picker = el("date-picker");
  const search = el("station-search");
  const buttons = document.querySelectorAll("[data-fuel]");
  let fuel = Object.hasOwn(stats.fuelLabels, params.get("fuel")) ? params.get("fuel") : "diesel";
  let day = stats.yesterday();
  let selectedDate = day;
  let market;
  let matches = [];
  let request = 0;

  async function fetchMarket(date) {
    const file = date === day ? "latest" : date;
    const remote = config.adviceUrl?.replace(/latest\.json$/, file + ".json");
    const local = (config.localAdviceUrl || "data/simple/latest.json").replace(/latest\.json$/, file + ".json");
    const localFirst = ["127.0.0.1", "localhost", "::1"].includes(location.hostname);
    for (const url of (localFirst ? [local, remote] : [remote, local]).filter(Boolean)) {
      try {
        const response = await fetch(url, { cache: "no-store" });
        if (!response.ok) continue;
        const payload = await response.json();
        if (payload?.analysis_date === date) return payload;
      } catch {
        // Try the other static mirror. Never substitute a different day.
      }
    }
    return null;
  }

  function renderChart(result) {
    const bars = el("hourly-prices");
    bars.replaceChildren();
    el("hourly-view").hidden = !result;
    if (!result) return;
    const spread = result.maximum - result.minimum;
    const show = (row) => {
      el("hourly-value").textContent =
        stats.ranges([row.hour]) + " · " + stats.formatPrice(row.average_price);
      for (const button of bars.children) {
        button.setAttribute("aria-pressed", String(Number(button.dataset.hour) === row.hour));
      }
    };
    for (const row of result.rows) {
      const hour = row.hour;
      const button = document.createElement("button");
      button.type = "button";
      button.dataset.hour = hour;
      const best = result.best.includes(hour);
      button.classList.toggle("best", best);
      const label = stats.ranges([hour]) + " · " + stats.formatPrice(row.average_price);
      button.setAttribute("aria-label", label + (best ? " · günstigster Durchschnitt" : ""));
      button.title = label;
      const height = spread === 0 ? 14 : 14 + (row.average_price - result.minimum) / spread * 86;
      button.style.setProperty("--height", height + "%");
      button.style.gridColumn = String(hour + 1);
      button.addEventListener("click", () => show(row));
      button.addEventListener("focus", () => show(row));
      bars.append(button);
    }
    el("low-price").textContent = stats.formatPrice(result.minimum);
    el("high-price").textContent = spread ? stats.formatPrice(result.maximum) : "";
    show(result.rows.find((row) => row.hour === result.best[0]));
  }

  function render(result, loading = false) {
    const title = selectedDate === day ? "Gestern am günstigsten" : "Am günstigsten";
    el("profile-title").textContent = title;
    el("profile-date").textContent = stats.formatDay(selectedDate);
    el("profile-best").textContent = result?.text || "";
    el("profile-price").textContent = result ? stats.formatPrice(result.minimum) : "";
    el("profile-message").textContent = loading ? "Stundenpreise werden geladen …" :
      !result ? "Für diesen Tag liegen noch keine vollständigen Stundenpreise vor." :
      stationPage ? "Niedrigster Stundenmittelwert dieser Tankstelle." :
      `Durchschnitt aus ${result.count.toLocaleString("de-DE")} Tankstellen in Deutschland.`;
    renderChart(result);
  }

  async function refresh() {
    const current = ++request;
    for (const button of buttons) {
      button.setAttribute("aria-pressed", String(button.dataset.fuel === fuel));
    }
    if (picker) {
      picker.max = day;
      picker.value = selectedDate;
      el("next-day").disabled = selectedDate === day;
    }
    render(null, true);
    if (search) {
      el("live-stations").href = "e10.html?fuel=" + fuel;
      el("live-stations").textContent = stats.fuelLabels[fuel] + " in deiner Nähe vergleichen →";
      showMatches();
    }
    let result;
    if (stationPage) {
      result = await stats.loadStation(params.get("id"), fuel);
    } else {
      if (!market || market.analysis_date !== selectedDate) {
        const response = await fetchMarket(selectedDate);
        if (current !== request) return;
        market = response;
      }
      result = stats.marketProfile(market, fuel, Date.now(), selectedDate);
    }
    if (current === request && day === stats.yesterday()) render(result);
  }

  function showMatches() {
    const results = el("station-matches");
    results.replaceChildren();
    for (const station of matches) {
      const item = document.createElement("li");
      const link = document.createElement("a");
      const name = station.name || station.brand || "Tankstelle";
      link.href = "chart.html?" + new URLSearchParams({
        id: station.uuid, fuel, name, lat: station.latitude, lng: station.longitude,
      });
      const address = [station.street, station.house_number, station.post_code, station.city].filter(Boolean).join(" ");
      const label = document.createElement("span");
      label.textContent = name;
      const detail = document.createElement("small");
      detail.textContent = address;
      label.append(detail);
      const best = document.createElement("strong");
      best.textContent = "…";
      link.append(label, best);
      item.append(link);
      results.append(item);
      stats.loadStation(station.uuid, fuel).then((result) => {
        if (best.isConnected) best.textContent = result?.text || "Keine Tagesdaten";
      });
    }
  }

  if (search) {
    search.addEventListener("submit", async (event) => {
      event.preventDefault();
      const terms = el("station-query").value.trim().toLocaleLowerCase("de").split(/\s+/);
      if (!terms[0]) return;
      const hint = el("search-message");
      hint.textContent = "Tankstellen werden gesucht …";
      matches = [];
      showMatches();
      try {
        const catalog = await window.TankzeitStationCatalog.loadCatalog();
        const filtered = catalog.filter((station) => {
          if (!stats.idPattern.test(station.uuid)) return false;
          const address = [station.name, station.brand, station.street, station.house_number,
            station.post_code, station.city].join(" ").toLocaleLowerCase("de");
          return terms.every((part) => address.includes(part));
        });
        matches = filtered.slice(0, 10);
        hint.textContent = !matches.length ? "Keine passende Tankstelle gefunden." :
          filtered.length > 10 ? `10 von ${filtered.length} Treffern · Gestern am günstigsten` :
          "Gestern am günstigsten";
        showMatches();
      } catch {
        hint.textContent = "Das Tankstellenverzeichnis ist gerade nicht erreichbar.";
      }
    });
  }

  if (stationPage) {
    el("station-name").textContent = params.get("name") || "Tankstelle";
    const lat = Number(params.get("lat"));
    const lng = Number(params.get("lng"));
    if (lat > 47 && lat < 56 && lng > 5 && lng < 16) {
      el("maps-link").href = `https://www.google.com/maps/dir/?api=1&destination=${lat},${lng}`;
      el("maps-link").hidden = false;
    }
  }
  if (picker) {
    const given = params.get("date");
    if (given && /^\d{4}-\d{2}-\d{2}$/.test(given) && given <= day && Number.isFinite(Date.parse(given))) {
      selectedDate = given;
    }
    function selectDate(date) {
      if (!date || date > day) date = day;
      selectedDate = date;
      params.set("date", date);
      history.replaceState(null, "", "?" + params);
      refresh();
    }
    picker.addEventListener("change", () => selectDate(picker.value));
    for (const [id, delta] of [["prev-day", -1], ["next-day", 1]]) {
      el(id).addEventListener("click", () =>
        selectDate(new Date(Date.parse(selectedDate) + delta * 86400000).toISOString().slice(0, 10)));
    }
  }
  for (const button of buttons) {
    button.addEventListener("click", () => {
      fuel = button.dataset.fuel;
      params.set("fuel", fuel);
      history.replaceState(null, "", "?" + params);
      refresh();
    });
  }
  stats.watchDay(() => {
    const follow = selectedDate === day;
    day = stats.yesterday();
    if (follow) selectedDate = day;
    refresh();
  });
  refresh();
})();
