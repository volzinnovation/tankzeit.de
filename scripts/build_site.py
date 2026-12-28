#!/usr/bin/env python3
"""Generate SEO station pages plus sitemap/robots for the root-served site."""

from __future__ import annotations

from collections import Counter
from datetime import date
import html
import json
import re
import shutil
import unicodedata
from pathlib import Path
from urllib.parse import quote

try:
    from .berlin_day import yesterday
    from .station_profile import valid_profile_prices
except ImportError:
    from berlin_day import yesterday
    from station_profile import valid_profile_prices

ROOT = Path(__file__).resolve().parents[1]
STATIONS_PATH = ROOT / "data" / "stations.json"
DATA2_DIR = ROOT / "data2"
STATION_DIR = ROOT / "station"
SITEMAP_PATH = ROOT / "sitemap.xml"
ROBOTS_PATH = ROOT / "robots.txt"
SITE_ORIGIN = "https://tankzeit.de"
SITE_NAME = "tankzeit.de"
SITE_LOGO_URL = f"{SITE_ORIGIN}/favicon-512.png"
SITE_SOCIAL_IMAGE_URL = f"{SITE_ORIGIN}/img/social-card-v2.png"
SITE_SOCIAL_IMAGE_ALT = (
    "Tankzeit Vorschaugrafik mit Logo und Hinweis auf beste Tankzeiten für Diesel, E10 und E5"
)
SITE_SOCIAL_IMAGE_WIDTH = 1200
SITE_SOCIAL_IMAGE_HEIGHT = 630

FUELS = ("diesel", "e10", "e5")
FUEL_LABELS = {
    "diesel": "Diesel",
    "e10": "E10",
    "e5": "E5",
}
ROOT_URLS = [
    "",
    "e10.html",
    "management.html",
    "info.html",
    "privacy.html",
    "imprint.html",
]
TOKEN_RE = re.compile(r"[A-Za-zÄÖÜäöüß]+")
EXACT_TOKEN_FALLBACKS = {
    "aeuussere": "äußere",
    "niederoefflingen": "niederöfflingen",
    "oeffingen": "öffingen",
}
TOKEN_FRAGMENT_FALLBACKS = (
    ("aecker", "äcker"),
    ("allgaeu", "allgäu"),
    ("boenn", "bönn"),
    ("braeu", "bräu"),
    ("broel", "bröl"),
    ("brueck", "brück"),
    ("buec", "büc"),
    ("caec", "cäc"),
    ("duehr", "dühr"),
    ("flaem", "fläm"),
    ("flueg", "flüg"),
    ("froschae", "fröschä"),
    ("gueter", "güter"),
    ("guetz", "gütz"),
    ("haeuer", "häuer"),
    ("haeus", "häus"),
    ("hoeld", "höld"),
    ("huett", "hütt"),
    ("koelsch", "kölsch"),
    ("koenig", "könig"),
    ("koes", "kös"),
    ("koeth", "köth"),
    ("koest", "köst"),
    ("kuepp", "küpp"),
    ("maeb", "mäb"),
    ("moench", "mönch"),
    ("muehl", "mühl"),
    ("muenst", "münst"),
    ("muer", "mür"),
    ("nuett", "nütt"),
    ("poess", "pöß"),
    ("roem", "röm"),
    ("roett", "rött"),
    ("schoef", "schöf"),
    ("schuett", "schütt"),
    ("strohgaeu", "strohgäu"),
    ("ueber", "über"),
    ("ueck", "ück"),
    ("voehl", "vöhl"),
)


def format_text(value: object) -> str:
    return html.escape(str(value or "").strip())


def json_for_script(value: object) -> str:
    return (
        json.dumps(value, ensure_ascii=False)
        .replace("&", "\\u0026")
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def truncate_text(value: object, limit: int) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def normalize_german_token(token: str) -> str:
    return (
        token.replace("Ä", "Ae")
        .replace("Ö", "Oe")
        .replace("Ü", "Ue")
        .replace("ä", "ae")
        .replace("ö", "oe")
        .replace("ü", "ue")
        .replace("ß", "ss")
        .lower()
    )


def has_german_diacritic(token: str) -> bool:
    return any(char in token for char in "ÄÖÜäöüß")


def apply_token_case(preferred: str, pattern: str) -> str:
    lower = preferred.lower()
    if pattern.isupper():
        return lower.replace("ß", "ẞ").upper()
    if pattern.islower():
        return lower
    if len(pattern) > 1 and pattern[:1].isupper() and pattern[1:].islower():
        return lower[:1].upper() + lower[1:]
    return preferred


def build_display_token_corrections(
    stations: list[dict[str, object]],
) -> dict[str, str]:
    groups: dict[str, Counter[str]] = {}
    for station in stations:
        for field in ("name", "brand", "street", "city"):
            value = str(station.get(field) or "").strip()
            for token in TOKEN_RE.findall(value):
                normalized = normalize_german_token(token)
                groups.setdefault(normalized, Counter())[token] += 1

    corrections: dict[str, str] = {}
    for counter in groups.values():
        umlauted = Counter(
            {
                token: count
                for token, count in counter.items()
                if has_german_diacritic(token)
            }
        )
        ascii_variants = [token for token in counter if token.isascii()]
        if not umlauted or not ascii_variants:
            continue
        preferred = max(umlauted.items(), key=lambda item: (item[1], len(item[0])))[0]
        for token in ascii_variants:
            corrections[token] = apply_token_case(preferred, token)
    return corrections


def restore_german_spelling(value: object, corrections: dict[str, str]) -> str:
    text = str(value or "").strip()
    if not text:
        return ""

    def replace_token(match: re.Match[str]) -> str:
        token = match.group(0)
        if token in corrections:
            return corrections[token]
        lowered = token.lower()
        if lowered in EXACT_TOKEN_FALLBACKS:
            return apply_token_case(EXACT_TOKEN_FALLBACKS[lowered], token)
        transliterated = lowered
        for source, target in TOKEN_FRAGMENT_FALLBACKS:
            transliterated = transliterated.replace(source, target)
        if transliterated != lowered:
            return apply_token_case(transliterated, token)
        if lowered.endswith("strasse"):
            stem = lowered[:-7]
            return apply_token_case(f"{stem}straße", token)
        return token

    return TOKEN_RE.sub(
        replace_token,
        text,
    )


def absolute_url(path: str) -> str:
    clean = path.lstrip("/")
    if not clean:
        return f"{SITE_ORIGIN}/"
    return f"{SITE_ORIGIN}/{clean}"


def station_page_path(station_id: str) -> str:
    return f"station/{station_id}.html"


def slugify(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    return slug or "tankstelle"


def legacy_station_page_path(name: str, station_id: str) -> str:
    return f"station/{slugify(name)}-{station_id}.html"


def has_valid_coordinates(station: dict[str, object]) -> bool:
    try:
        latitude = float(station.get("latitude") or 0)
        longitude = float(station.get("longitude") or 0)
    except (TypeError, ValueError):
        return False
    return 47.0 <= latitude <= 56.0 and 5.0 <= longitude <= 16.0


def station_address(station: dict[str, object]) -> str:
    parts = [
        str(station.get("street") or "").strip(),
        str(station.get("house_number") or "").strip(),
    ]
    street = " ".join(part for part in parts if part).strip()
    city_line = " ".join(
        part
        for part in (
            str(station.get("post_code") or "").strip(),
            str(station.get("city") or "").strip(),
        )
        if part
    ).strip()
    return "<br />".join(filter(None, (format_text(street), format_text(city_line))))


def load_station_stats(station_id: str) -> dict[str, dict[str, object]]:
    normalized_id = station_id.replace("-", "/")
    day = yesterday()
    stats_by_fuel: dict[str, dict[str, object]] = {}
    for fuel in FUELS:
        path = DATA2_DIR / normalized_id / f"{fuel}.json"
        if not path.exists():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        if (
            valid_profile_prices(payload, day) is not None
            and payload.get("station_id") == station_id.lower()
            and payload.get("fuel") == fuel
        ):
            stats_by_fuel[fuel] = payload
    return stats_by_fuel


def profile_date_text(stats: dict[str, object]) -> str:
    return date.fromisoformat(str(stats["analysis_end"])).strftime("%d.%m.%Y")


def fuel_range_text(stats: dict[str, object] | None) -> str:
    if not stats:
        return "Keine Preisspanne verfügbar."
    minimum = stats.get("minabs")
    maximum = stats.get("maxabs")
    try:
        return f"{float(minimum):.3f} - {float(maximum):.3f} €/l"
    except (TypeError, ValueError):
        return "Keine Preisspanne verfügbar."


def fuel_best_text(stats: dict[str, object] | None) -> str:
    if not stats:
        return "Keine Bestzeit hinterlegt."
    hours = stats["besthours"]
    if len(hours) == len(stats["hourly"]):
        return "Ganztägig"
    parts = []
    start = end = hours[0]
    for hour in hours[1:]:
        if hour == end + 1:
            end = hour
        else:
            parts.append(f"{start} - {end + 1}h")
            start = end = hour
    parts.append(f"{start} - {end + 1}h")
    return ", ".join(parts)


def fuel_summary(fuel: str, stats: dict[str, object]) -> str:
    return (
        f"Günstigste Stunden für {FUEL_LABELS[fuel]} am {profile_date_text(stats)}"
        f" · {fuel_best_text(stats)}"
    )


def build_station_description(
    name: str,
    city: str,
    street: str,
    stats_by_fuel: dict[str, dict[str, object]],
) -> str:
    snippets: list[str] = []
    for fuel in ("diesel", "e10", "e5"):
        stats = stats_by_fuel.get(fuel)
        if not stats:
            continue
        snippets.append(fuel_summary(fuel, stats))
    best_summary = (
        " · ".join(snippets[:3]) if snippets else "Tagesprofile für Diesel, E10 und E5"
    )
    place = ", ".join(part for part in (street, city) if part)
    if place:
        return f"{name} in {place}. {best_summary}. Direktlinks für Diesel, E10 und E5 auf tankzeit.de."
    return f"{name}. {best_summary}. Direktlinks für Diesel, E10 und E5 auf tankzeit.de."


def build_station_social_title(name: str, city: str) -> str:
    place = city.strip() or "Deutschland"
    return truncate_text(f"{name} in {place} | Tankzeit", 70)


def build_station_social_description(
    stats_by_fuel: dict[str, dict[str, object]],
) -> str:
    lead = "Tagesprofile für Diesel, E10 und E5."
    for fuel in FUELS:
        stats = stats_by_fuel.get(fuel)
        if stats:
            lead = f"{fuel_summary(fuel, stats)}."
            break
    return truncate_text(
        f"{lead} Direktlinks zu Diesel-, E10- und E5-Charts auf tankzeit.de.",
        180,
    )


def fuel_chart_url(station_id: str, fuel: str, name: str, latitude: object, longitude: object) -> str:
    return (
        f"/chart.html?id={quote(station_id)}"
        f"&fuel={quote(fuel)}"
        f"&name={quote(name)}"
        f"&lat={quote(str(latitude))}"
        f"&lng={quote(str(longitude))}"
    )


def attribute_url(url: str) -> str:
    return html.escape(url, quote=True)


def build_legacy_alias_page(canonical_url: str) -> str:
    canonical_href = attribute_url(canonical_url)
    return f"""<!doctype html>
<html lang="de">
  <head>
    <meta charset="UTF-8" />
    <meta http-equiv="refresh" content="0; url={canonical_href}" />
    <link rel="canonical" href="{canonical_href}" />
    <meta name="robots" content="noindex,follow" />
    <title>Weiterleitung | tankzeit.de</title>
    <script>
      location.replace({json_for_script(canonical_url)});
    </script>
  </head>
  <body>
    <p>
      Diese Seite ist umgezogen.
      <a href="{canonical_href}">Zur aktuellen URL</a>
    </p>
  </body>
</html>
"""


def build_fuel_cards(
    station_id: str,
    name: str,
    latitude: object,
    longitude: object,
    stats_by_fuel: dict[str, dict[str, object]],
) -> str:
    cards: list[str] = []
    for fuel in FUELS:
        stats = stats_by_fuel.get(fuel)
        day_label = f" am {profile_date_text(stats)}" if stats else ""
        profile_day = stats["analysis_end"] if stats else ""
        chart_url = attribute_url(
            fuel_chart_url(station_id, fuel, name, latitude, longitude)
        )
        cards.append(
            "<article class=\"station-fuel-card\">"
            f"<h3>{FUEL_LABELS[fuel]}</h3>"
            f"<div data-profile-day=\"{format_text(profile_day)}\" hidden>"
            f"<p><strong>Günstigste Stunden{day_label}</strong> {format_text(fuel_best_text(stats))}</p>"
            f"<p><strong>Preisspanne{day_label}</strong> {format_text(fuel_range_text(stats))}</p>"
            "</div><p data-profile-missing>Keine aktuellen Tagesdaten verfügbar.</p>"
            f"<a class=\"link-btn secondary-link\" href=\"{chart_url}\">Chart öffnen</a>"
            "</article>"
        )
    return "".join(cards)


def build_station_page(
    station: dict[str, object],
    corrections: dict[str, str],
) -> tuple[str, str]:
    station_id = str(station.get("uuid") or "").strip()
    name = restore_german_spelling(station.get("name") or "Tankstelle", corrections)
    brand = restore_german_spelling(station.get("brand") or "", corrections)
    street = restore_german_spelling(
        " ".join(
            part
            for part in (
                str(station.get("street") or "").strip(),
                str(station.get("house_number") or "").strip(),
            )
            if part
        ).strip(),
        corrections,
    )
    postcode = str(station.get("post_code") or "").strip()
    city = restore_german_spelling(station.get("city") or "", corrections)
    latitude = float(station.get("latitude") or 0)
    longitude = float(station.get("longitude") or 0)
    canonical_path = station_page_path(station_id)
    canonical_url = absolute_url(canonical_path)
    navigation_app_url = (
        f"geo:{latitude},{longitude}?q={latitude},{longitude}({quote(name)})"
    )
    google_maps_url = f"https://www.google.com/maps/dir/?api=1&destination={latitude},{longitude}"
    canonical_href = attribute_url(canonical_url)
    navigation_app_href = attribute_url(navigation_app_url)
    google_maps_href = attribute_url(google_maps_url)
    stats_by_fuel = load_station_stats(station_id)
    profile = next(iter(stats_by_fuel.values()), None)
    profile_day = str(profile["analysis_end"]) if profile else ""
    day_label = f" · {profile_date_text(profile)}" if profile else ""
    description = build_station_description(name, city, street, stats_by_fuel)
    social_title = build_station_social_title(name, city or postcode or "Deutschland")
    social_description = build_station_social_description(stats_by_fuel)
    brand_line = f"{brand} · " if brand else ""
    city_line = " ".join(part for part in (postcode, city) if part).strip()
    address_html = "<br />".join(
        part for part in (format_text(street), format_text(city_line)) if part
    )
    city_title = city or postcode or "Deutschland"
    diesel_chart_url = attribute_url(
        fuel_chart_url(station_id, "diesel", name, latitude, longitude)
    )
    e10_chart_url = attribute_url(
        fuel_chart_url(station_id, "e10", name, latitude, longitude)
    )
    e5_chart_url = attribute_url(
        fuel_chart_url(station_id, "e5", name, latitude, longitude)
    )
    structured_data = {
        "@context": "https://schema.org",
        "@type": "GasStation",
        "name": name,
        "brand": {"@type": "Brand", "name": brand} if brand else None,
        "address": {
            "@type": "PostalAddress",
            "streetAddress": street,
            "postalCode": postcode,
            "addressLocality": city,
            "addressCountry": "DE",
        },
        "geo": {
            "@type": "GeoCoordinates",
            "latitude": latitude,
            "longitude": longitude,
        },
        "url": canonical_url,
    }
    structured_data = {key: value for key, value in structured_data.items() if value}
    structured_data["image"] = SITE_LOGO_URL
    page_html = f"""<!doctype html>
<html lang="de">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover" />
    <meta name="robots" content="index,follow,max-image-preview:large,max-snippet:-1,max-video-preview:-1" />
    <meta name="application-name" content="{SITE_NAME}" />
    <meta name="apple-mobile-web-app-title" content="Tankzeit" />
    <meta name="mobile-web-app-capable" content="yes" />
    <title>{format_text(name)} in {format_text(city_title)} | Tagesprofile für Diesel, E10 und E5 | tankzeit.de</title>
    <meta name="description" content="{format_text(description)}" />
    <link rel="canonical" href="{canonical_href}" />
    <link rel="icon" href="/favicon.ico" sizes="any" />
    <link rel="icon" type="image/png" sizes="192x192" href="/favicon-192.png" />
    <link rel="apple-touch-icon" href="/apple-touch-icon.png" />
    <link rel="manifest" href="/site.webmanifest" />
    <meta property="og:type" content="website" />
    <meta property="og:locale" content="de_DE" />
    <meta property="og:site_name" content="{SITE_NAME}" />
    <meta property="og:title" content="{format_text(social_title)}" />
    <meta property="og:description" content="{format_text(social_description)}" />
    <meta property="og:url" content="{canonical_href}" />
    <meta property="og:image" content="{SITE_SOCIAL_IMAGE_URL}" />
    <meta property="og:image:type" content="image/png" />
    <meta property="og:image:width" content="{SITE_SOCIAL_IMAGE_WIDTH}" />
    <meta property="og:image:height" content="{SITE_SOCIAL_IMAGE_HEIGHT}" />
    <meta property="og:image:alt" content="{format_text(SITE_SOCIAL_IMAGE_ALT)}" />
    <meta name="twitter:card" content="summary_large_image" />
    <meta name="twitter:title" content="{format_text(social_title)}" />
    <meta name="twitter:description" content="{format_text(social_description)}" />
    <meta name="twitter:image" content="{SITE_SOCIAL_IMAGE_URL}" />
    <meta name="twitter:image:alt" content="{format_text(SITE_SOCIAL_IMAGE_ALT)}" />
    <meta name="theme-color" content="#0f766e" />
    <link rel="stylesheet" href="/styles.css" />
    <script type="application/ld+json">{json_for_script(structured_data)}</script>
  </head>
  <body class="station-page station-page-daily">
    <main class="station-shell">
      <a class="legal-back" href="/index.html">← Zur App</a>

      <section class="station-hero">
        <p class="legal-kicker">Tankzeit Station<span data-profile-day="{format_text(profile_day)}" hidden>{day_label}</span></p>
        <h1>{format_text(name)}</h1>
        <p class="station-summary">{brand_line}{address_html}</p>
        <div class="station-chip-row" data-profile-day="{format_text(profile_day)}" hidden>
          <span class="station-chip">Diesel: {format_text(fuel_best_text(stats_by_fuel.get("diesel")))}</span>
          <span class="station-chip">E10: {format_text(fuel_best_text(stats_by_fuel.get("e10")))}</span>
          <span class="station-chip">E5: {format_text(fuel_best_text(stats_by_fuel.get("e5")))}</span>
        </div>
        <p class="station-summary">
          Tankzeit zeigt für jeden Kraftstoff die Stunden mit dem niedrigsten Durchschnittspreis am angegebenen Tag.
          Je länger ein Preis galt, desto stärker geht er in den Stundendurchschnitt ein.
          Die Preise stammen von Tankerkönig.
        </p>
        <div class="station-actions">
          <a class="link-btn" href="{diesel_chart_url}">Diesel-Chart</a>
          <a class="link-btn secondary-link" href="{e10_chart_url}">E10-Chart</a>
          <a class="link-btn secondary-link" href="{e5_chart_url}">E5-Chart</a>
          <a class="link-btn secondary-link" href="{navigation_app_href}">Navigation-App</a>
          <a class="link-btn secondary-link" href="{google_maps_href}" target="_blank" rel="noopener noreferrer">Google Maps</a>
        </div>
      </section>

      <section class="legal-card">
        <h2>Tankstelle im Überblick</h2>
        <p class="legal-intro">
          Diese statische Seite dient als Direktlink für Suchmaschinen und Verweise auf eine einzelne Tankstelle.
          Die interaktiven Detailcharts öffnest du über die Kraftstoffkarten oben.
        </p>

        <h3>Adresse</h3>
        <p>{address_html}</p>

        <h3>Preisprofile je Kraftstoff</h3>
        <div class="station-fuel-grid">
          {build_fuel_cards(station_id, name, latitude, longitude, stats_by_fuel)}
        </div>

        <p class="station-note">
          Datenquellen: Tankerkönig / MTS-K, tankzeit.de Auswertungspipeline. Koordinaten und Stationsstammdaten stammen aus dem veröffentlichten Stationskatalog.
        </p>
      </section>
    </main>
    <script src="/app-stats.js"></script>
    <script>
      function updateProfiles() {{
        const day = window.TankzeitStats.yesterday();
        document.querySelectorAll("[data-profile-day]").forEach((el) => {{
          const current = el.dataset.profileDay === day;
          el.hidden = !current;
          const fallback = el.nextElementSibling;
          if (fallback && fallback.hasAttribute("data-profile-missing")) fallback.hidden = current;
        }});
      }}
      updateProfiles();
      window.TankzeitStats.watchDay(updateProfiles);
    </script>
  </body>
</html>
"""
    return canonical_path, page_html


def write_station_pages() -> list[str]:
    stations = json.loads(STATIONS_PATH.read_text(encoding="utf-8"))
    corrections = build_display_token_corrections(
        [station for station in stations if isinstance(station, dict)]
    )
    if STATION_DIR.exists():
        shutil.rmtree(STATION_DIR)
    STATION_DIR.mkdir(parents=True, exist_ok=True)

    page_paths: list[str] = []
    for station in stations:
        if not isinstance(station, dict):
            continue
        station_id = str(station.get("uuid") or "").strip()
        name = str(station.get("name") or "").strip()
        if not station_id or not name or not has_valid_coordinates(station):
            continue
        page_path, page_html = build_station_page(station, corrections)
        target = ROOT / page_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page_html, encoding="utf-8")
        legacy_path = legacy_station_page_path(name, station_id)
        if legacy_path != page_path:
            legacy_target = ROOT / legacy_path
            legacy_target.write_text(
                build_legacy_alias_page(absolute_url(page_path)),
                encoding="utf-8",
            )
        page_paths.append(page_path)
    return page_paths


def write_sitemap(page_paths: list[str]) -> None:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ]
    for path in ROOT_URLS + page_paths:
        lines.append("  <url>")
        lines.append(f"    <loc>{html.escape(absolute_url(path))}</loc>")
        lines.append("  </url>")
    lines.append("</urlset>")
    SITEMAP_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_robots() -> None:
    ROBOTS_PATH.write_text(
        "User-agent: *\n"
        "Allow: /\n\n"
        f"Sitemap: {absolute_url('sitemap.xml')}\n",
        encoding="utf-8",
    )


def main() -> None:
    page_paths = write_station_pages()
    write_sitemap(page_paths)
    write_robots()
    print(f"Generated {len(page_paths)} station pages.")


if __name__ == "__main__":
    main()
