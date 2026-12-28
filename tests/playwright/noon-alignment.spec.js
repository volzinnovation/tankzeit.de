const fs = require("fs");
const path = require("path");
const http = require("http");
const { execFileSync } = require("child_process");
const { test, expect } = require("@playwright/test");

const {
  marketFixture, nearbyStationsResponse, stationId, stationIdPath, stationStatsFixture,
} = require("./fixtures/noonAlignmentFixtures");

const repoRoot = path.resolve(__dirname, "..", "..");
const MIME_TYPES = {
  ".css": "text/css; charset=utf-8",
  ".html": "text/html; charset=utf-8",
  ".ico": "image/x-icon",
  ".js": "text/javascript; charset=utf-8",
  ".json": "application/json; charset=utf-8",
  ".png": "image/png",
  ".svg": "image/svg+xml",
};

let server;
let baseUrl;

test.use({
  locale: "de-DE",
  timezoneId: "UTC",
});

test.describe.configure({ mode: "serial" });

test.beforeAll(async () => {
  server = http.createServer((request, response) => {
    serveStaticAsset(request, response);
  });

  await new Promise((resolve) => {
    server.listen(0, "127.0.0.1", resolve);
  });

  const { port } = server.address();
  baseUrl = `http://127.0.0.1:${port}`;
});

test.afterAll(async () => {
  if (!server) return;
  await new Promise((resolve, reject) => {
    server.close((error) => {
      if (error) {
        reject(error);
        return;
      }
      resolve();
    });
  });
});

test.beforeEach(async ({ page }) => {
  await page.route("**/*", (route) =>
    route.request().url().startsWith(baseUrl) ? route.continue() : route.abort());
  await page.route("**/data/simple/latest.json", (route) => route.fulfill({ json: marketFixture() }));
  await page.route("**/data/stations.json", (route) => route.fulfill({ json: [{
    uuid: stationId, name: "Stadtpark", city: "Berlin", post_code: "10115", latitude: 52.52, longitude: 13.405,
  }] }));
  for (const fuel of ["e10", "e5", "diesel"]) {
    await page.route(`**/data2/${stationIdPath}/${fuel}.json`, (route) =>
      route.fulfill({ json: stationStatsFixture(fuel) }));
  }
});

async function simulateDay(page) {
  await page.clock.install({ time: new Date("2027-01-06T14:30:00+01:00") });
}

test("legacy station pages suppress old noon recommendations", async ({ page }) => {
  await page.goto(`${baseUrl}/station/00060002-cb47-4444-8888-acdc00000001.html`);
  await expect(page.locator(".station-chip-row")).toBeHidden();
  await expect(page.locator(".station-fuel-card p").first()).toBeHidden();
  await expect(page.locator(".station-fuel-card a").first()).toBeVisible();
});

test("generated station advice expires at Berlin midnight", async ({ page }) => {
  const station = {
    uuid: stationId, name: "Test", city: "Berlin", latitude: 52.52, longitude: 13.405,
  };
  const profiles = Object.fromEntries(
    ["diesel", "e10", "e5"].map((fuel) => [fuel, stationStatsFixture(fuel)]),
  );
  const html = execFileSync("python3", ["-c", `
import json, sys
from scripts import build_site
data = json.load(sys.stdin)
build_site.load_station_stats = lambda _: data["profiles"]
print(build_site.build_station_page(data["station"], {})[1])
`], { cwd: repoRoot, input: JSON.stringify({ station, profiles }), encoding: "utf8" });
  await page.route("**/station/synthetic-test.html", (route) =>
    route.fulfill({ contentType: "text/html", body: html }));
  await simulateDay(page);
  await page.goto(`${baseUrl}/station/synthetic-test.html`);
  await expect(page.locator(".station-fuel-card [data-profile-day]").first()).toBeVisible();
  await expect(page.locator(".station-fuel-card [data-profile-missing]").first()).toBeHidden();
  await page.clock.setFixedTime(new Date("2027-01-07T00:01:00+01:00"));
  await page.evaluate(() => window.dispatchEvent(new Event("pageshow")));
  await expect(page.locator(".station-fuel-card [data-profile-day]").first()).toBeHidden();
  await expect(page.locator(".station-chip-row")).toBeHidden();
  await expect(page.locator(".station-fuel-card [data-profile-missing]").first()).toBeVisible();
});

test("home compares yesterday by fuel and opens a station's own profile", async ({ page }) => {
  await simulateDay(page);
  await page.goto(baseUrl);
  await expect(page.locator("#profile-best")).toHaveText("20–21 Uhr");
  await expect(page.getByRole("link", { name: "Tankzeit im App Store öffnen" }))
    .toHaveAttribute("href", "https://apps.apple.com/de/app/tankzeit/id6759522835");
  await expect(page.locator("#hourly-prices button")).toHaveCount(24);
  await page.locator('[data-fuel="e10"]').click();
  await expect(page.locator("#profile-best")).toHaveText("18–19 Uhr");
  await page.getByRole("searchbox").fill("10115");
  await page.getByRole("button", { name: "Suchen" }).click();
  await expect(page.locator("#station-matches")).toContainText("18–19 Uhr");
  await page.locator("#station-matches a").click();
  await expect(page.locator("#station-name")).toHaveText("Stadtpark");
  await expect(page.locator("#profile-price")).toHaveText("1,779 €/l");
  await page.locator('[data-fuel="e5"]').click();
  await expect(page.locator("#profile-best")).toHaveText("6–7 Uhr");
  await page.locator('[data-hour="14"]').click();
  await expect(page.locator("#hourly-value")).toContainText("14–15 Uhr");
  await page.clock.fastForward(10 * 3600000);
  await expect(page.locator("#profile-best")).toBeEmpty();
  await expect(page.locator("#hourly-view")).toBeHidden();
});

test("dated statistics use only the selected date and cohort", async ({ page }) => {
  await simulateDay(page);
  await page.route("**/data/simple/2027-01-04.json", (route) => route.fulfill({ json: marketFixture("2027-01-04") }));
  await page.goto(baseUrl + "/management.html");
  await expect(page.locator("#profile-date")).toHaveText("5. Januar 2027");
  await page.locator("#prev-day").click();
  await expect(page.locator("#profile-date")).toHaveText("4. Januar 2027");
  await expect(page.locator("#profile-best")).toHaveText("20–21 Uhr");
  await page.locator("#prev-day").click();
  await expect(page.locator("#profile-message")).toContainText("keine vollständigen Stundenpreise");
  await expect(page.locator("#profile-best")).toBeEmpty();
});

test("home handles an unavailable feed and a fallback mirror", async ({ page }) => {
  await simulateDay(page);
  await page.route(baseUrl + "/data/simple/latest.json", (route) => route.abort());
  await page.goto(baseUrl);
  await expect(page.locator("#profile-best")).toHaveText("20–21 Uhr");
  await page.route("**/data/simple/latest.json", (route) => route.fulfill({ json: { besthours: [11] } }));
  await page.reload();
  await expect(page.locator("#profile-message")).toContainText("keine vollständigen Stundenpreise");
  await expect(page.locator("#profile-best")).toBeEmpty();
});

test("e10.html shows the station's lowest hourly average and time", async ({ page }) => {
  await simulateDay(page);
  await routeFixtureResponses(page);
  await page.goto(`${baseUrl}/e10.html`);
  await page.evaluate(() => handleLocation({ coords: { latitude: 52.52, longitude: 13.405 } }));
  await expect(page.locator(`#${stationId}-minimum`)).toHaveText("18–19 Uhr");
  await expect(page.locator(`#${stationId}-profile`)).toHaveText("1,779 €/l");
  await expect(page.locator("thead th")).toHaveText([
    "", "Name", "Gestern am günstigsten", "Preis €/l", "Günstigstes Stundenmittel", "Entfernung",
  ]);
  await expect(page.locator(`#${stationId} td`).nth(1).locator("a")).toHaveAttribute(
    "href", `station/${stationId}.html`,
  );
  await expect(page.locator(`#${stationId} td`).nth(5)).toHaveText("1.2 km");
});

test("price.html renders query-controlled station labels as text", async ({ page }) => {
  await page.route("**/data/brent.json", (route) => route.fulfill({ json: { brent_eur_per_crude_liter: 0.41 } }));
  const payload = '<img src=x onerror="window.__xss_price=1">';

  await page.goto(
    `${baseUrl}/price.html?fuel=diesel&price=1.80&brand=${encodeURIComponent(payload)}`,
  );

  await expect(page.locator("#brent-steps")).toContainText(payload);
  await expect(page.locator("#brent-steps img")).toHaveCount(0);
  expect(await page.evaluate(() => window.__xss_price)).toBeUndefined();
});

test("e10.html rejects malformed live station fields before rendering", async ({
  page,
}) => {
  await routeMalformedStationResponse(page);

  await page.goto(`${baseUrl}/e10.html`);
  await page.evaluate(() => {
    handleLocation({ coords: { latitude: 52.52, longitude: 13.405 } });
  });

  await expect(page.locator("#stations tr")).toHaveCount(1);
  await expect(page.locator(`#${stationId}`)).toBeVisible();
  await expect(page.locator("#stations")).not.toContainText("Bad Station");
  await expect(page.locator("#stations img")).toHaveCount(0);
  expect(await page.evaluate(() => window.__xss_station)).toBeUndefined();
});

test("favoriten.html hides live prices when the live price endpoint is unavailable", async ({
  page,
}) => {
  await simulateDay(page);
  await routeFavoriteFailureResponses(page);
  await page.addInitScript(({ favoriteId }) => {
    localStorage.setItem("ids", JSON.stringify([favoriteId]));
    localStorage.setItem(
      "fav",
      JSON.stringify([
        {
          id: favoriteId,
          name: "Stadtpark",
          lat: 52.52,
          lng: 13.405,
        },
      ]),
    );
  }, { favoriteId: stationId });

  await page.goto(`${baseUrl}/favoriten.html`);

  await expect(page.locator("#status")).toContainText(
    "Tankzeit und Detailansichten bleiben verfügbar.",
  );
  await expect(page.locator(`#${stationId}-e10`)).toHaveText("Livepreis nicht verfügbar");
  await expect(page.locator(`#${stationId}-diesel`)).toHaveText("Livepreis nicht verfügbar");
  await expect(page.locator(`#${stationId}-time-e10`)).toHaveText("E10 · 18–19 Uhr");
  await expect(page.locator(`#${stationId}-time-diesel`)).toHaveText("Diesel · 20–21 Uhr");
});

async function routeFixtureResponses(page) {
  await page.route("https://fonts.googleapis.com/**", (route) => route.abort());
  await page.route("https://fonts.gstatic.com/**", (route) => route.abort());
  await page.route("https://cdnjs.cloudflare.com/**", (route) => route.abort());
  await page.route("https://creativecommons.tankerkoenig.de/json/list.php**", (route) => {
    route.fulfill({
      status: 200,
      contentType: "application/json; charset=utf-8",
      body: JSON.stringify(nearbyStationsResponse),
    });
  });
}

async function routeFavoriteFailureResponses(page) {
  await page.route("https://creativecommons.tankerkoenig.de/json/prices.php**", (route) => {
    route.fulfill({
      status: 200,
      contentType: "application/json; charset=utf-8",
      body: JSON.stringify({
        ok: false,
        status: "error",
        message: "Key existiert nicht oder ist deaktiviert",
      }),
    });
  });
}

async function routeMalformedStationResponse(page) {
  await page.route("https://creativecommons.tankerkoenig.de/json/list.php**", (route) => {
    const safeStation = nearbyStationsResponse.stations[0];
    route.fulfill({
      status: 200,
      contentType: "application/json; charset=utf-8",
      body: JSON.stringify({
        ...nearbyStationsResponse,
        stations: [
          {
            ...safeStation,
            id: 'bad" autofocus onfocus="window.__xss_station=1',
            name: 'Bad Station <img src=x onerror="window.__xss_station=1">',
            brand: "EVIL",
            lat: '52.52" onclick="window.__xss_station=1',
            lng: 13.405,
            diesel: '<img src=x onerror="window.__xss_station=1">',
            e10: '<img src=x onerror="window.__xss_station=1">',
          },
          safeStation,
        ],
      }),
    });
  });
}

function serveStaticAsset(request, response) {
  const requestUrl = new URL(request.url, "http://127.0.0.1");
  let pathname = decodeURIComponent(requestUrl.pathname);
  if (pathname === "/") pathname = "/index.html";

  const resolvedPath = path.resolve(repoRoot, `.${pathname}`);
  if (!resolvedPath.startsWith(repoRoot)) {
    response.writeHead(403, { "Content-Type": "text/plain; charset=utf-8" });
    response.end("Forbidden");
    return;
  }

  let filePath = resolvedPath;
  if (fs.existsSync(filePath) && fs.statSync(filePath).isDirectory()) {
    filePath = path.join(filePath, "index.html");
  }

  if (!fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) {
    response.writeHead(404, { "Content-Type": "text/plain; charset=utf-8" });
    response.end("Not Found");
    return;
  }

  const extname = path.extname(filePath).toLowerCase();
  const contentType = MIME_TYPES[extname] || "application/octet-stream";
  response.writeHead(200, { "Content-Type": contentType });

  if (request.method === "HEAD") {
    response.end();
    return;
  }

  fs.createReadStream(filePath).pipe(response);
}

const capsUrl = "https://live-eu.woladen.de/v1/fuel/price-caps";
const cap = {
  status: "active", source: "1070746357198643200", published_on: "2027-01-05",
  valid_from: "2027-01-06T12:00:00+01:00", valid_until: "2027-01-07T12:00:00+01:00",
  standard: { e5: 187, e10: 181, diesel: 177 }, motorway: { e5: 222, e10: 216, diesel: 212 },
};

test("landing page ignores prelaunch, marked test and expired caps", async ({ page }) => {
  await page.route("**/data/simple/**", (route) => route.abort());
  let requests = 0;
  let response = { ...cap, test: true };
  await page.route(capsUrl, (route) => {
    requests++;
    return route.fulfill({ json: response });
  });
  await page.clock.install({ time: new Date("2027-01-06T11:58:00+01:00") });
  await page.goto(baseUrl);
  const summary = page.locator("#price-cap-summary");
  await expect(summary).toBeHidden();
  expect(requests).toBe(0);
  await page.clock.fastForward(120000);
  await expect.poll(() => requests).toBe(1);
  await expect(summary).toBeHidden();
  response = cap;
  await page.clock.fastForward(240000);
  await expect(summary).toBeVisible();
  await expect(summary).toContainText("6. Januar 2027, 12 Uhr");
  await expect(summary.locator("td")).toHaveText([
    "1,87 €/l", "2,22 €/l", "1,81 €/l", "2,16 €/l", "1,77 €/l", "2,12 €/l",
  ]);
  await page.clock.fastForward(24 * 60 * 60 * 1000);
  await expect(summary).toBeHidden();
});

test("nearby prices warn on an overage and remove the warning after five minutes", async ({ page }) => {
  await routeFixtureResponses(page);
  await page.clock.install({ time: new Date("2027-01-06T14:30:00+01:00") });
  await page.route(capsUrl, (route) => route.fulfill({ json: cap }));
  let registries = 0;
  await page.route("**/data/price-cap-stations.json", (route) => {
    registries++;
    return route.fulfill({ json: { version: 1, standard: [stationId], motorway: [] } });
  });
  await page.goto(baseUrl + "/e10.html");
  await page.evaluate(() => handleLocation({ coords: { latitude: 52.52, longitude: 13.405 } }));
  const row = page.locator("#stations tr").first();
  await expect(row).toHaveCSS("background-color", "rgb(254, 226, 226)");
  await expect(row).toContainText("Höchstpreis 1,81 €/l");
  await expect(row).toContainText("4,0 ct/l darüber");
  await page.clock.fastForward(301000);
  await expect(page.locator(".price-cap-comparison, .price-cap-exceeded")).toHaveCount(0);
  await page.getByRole("button", { name: "Livepreise aktualisieren" }).click();
  await expect(row).toContainText("4,0 ct/l darüber");
  expect(registries).toBe(1);
});

test("favorites use motorway limits and never compare a price fetched before noon to the new cap", async ({ page }) => {
  await page.clock.install({ time: new Date("2027-01-07T11:59:00+01:00") });
  await page.addInitScript((id) => {
    localStorage.setItem("ids", JSON.stringify([id]));
    localStorage.setItem("fav", JSON.stringify([{ id, name: "Test-Raststätte" }]));
  }, stationId);
  let response = cap;
  await page.route(capsUrl, (route) => route.fulfill({ json: response }));
  await page.route("**/data/price-cap-stations.json", (route) =>
    route.fulfill({ json: { version: 1, standard: [], motorway: [stationId] } }));
  await page.route("https://creativecommons.tankerkoenig.de/json/prices.php**", (route) =>
    route.fulfill({ json: { ok: true, prices: { [stationId]: { status: "open", e10: 2.16, diesel: 2.099 } } } }));
  await page.goto(baseUrl + "/favoriten.html");
  await expect(page.locator("#favorites")).toContainText("Am Limit");
  await expect(page.locator("#favorites")).toContainText("2,1 ct/l darunter");
  await expect(page.locator(".price-cap-exceeded")).toHaveCount(0);
  response = { ...cap, published_on: "2027-01-06", valid_from: cap.valid_until,
    valid_until: "2027-01-08T12:00:00+01:00" };
  const received = page.waitForResponse(capsUrl);
  await page.clock.fastForward(61000);
  await received;
  await expect(page.locator(".price-cap-comparison")).toHaveCount(0);
});
