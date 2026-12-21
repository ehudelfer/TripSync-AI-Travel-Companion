import { initializeApp, getApp, getApps } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js";
import { getDatabase, ref, onValue, set, push, update, remove, get } from "https://www.gstatic.com/firebasejs/10.14.1/firebase-database.js";
import { emailDeliveryConfig, firebaseConfig } from "./firebase-config.js";

const CACHE_KEY = "tripsync-cloud-snapshots-v2";
const PENDING_KEY = "tripsync-cloud-pending-v1";
const app = getApps().length ? getApp() : initializeApp(firebaseConfig);
const database = getDatabase(app);
const root = document.querySelector("[data-static-app]");
const offlineNotice = document.getElementById("offline-notice");
const toast = document.getElementById("dashboard-toast");
const ITEM_TYPES = ["destination", "attraction", "activity", "accommodation", "dining", "transit", "rental", "ticket", "shopping"];
const EXPENSE_CATEGORIES = ["Food", "Transportation", "Accommodation", "Leisure", "Other"];
const COUNTRY_FALLBACKS = [
  ["IT", "ITALY", ["Europe/Rome"]], ["CH", "SWITZERLAND", ["Europe/Zurich"]],
  ["US", "UNITED STATES", ["America/New_York", "America/Chicago", "America/Denver", "America/Los_Angeles"]],
  ["GB", "UNITED KINGDOM", ["Europe/London"]], ["FR", "FRANCE", ["Europe/Paris"]],
  ["JP", "JAPAN", ["Asia/Tokyo"]], ["KR", "SOUTH KOREA", ["Asia/Seoul"]],
  ["IL", "ISRAEL", ["Asia/Jerusalem"]], ["ES", "SPAIN", ["Europe/Madrid"]],
  ["DE", "GERMANY", ["Europe/Berlin"]], ["CA", "CANADA", ["America/Toronto"]],
  ["AU", "AUSTRALIA", ["Australia/Sydney"]], ["NL", "NETHERLANDS", ["Europe/Amsterdam"]],
  ["PT", "PORTUGAL", ["Europe/Lisbon"]], ["GR", "GREECE", ["Europe/Athens"]],
];
const ISO_CURRENCIES = "AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BOV BRL BSD BTN BWP BYN BZD CAD CDF CHE CHF CHW CLF CLP CNY COP COU CRC CUC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD GNF GTQ GYD HKD HNL HRK HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MXV MYR MZN NAD NGN NIO NOK NPR NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SLL SOS SRD SSP STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD USN UYI UYU UYW UZS VED VES VND VUV WST XAF XAG XAU XBA XBB XBC XBD XCD XCG XDR XOF XPD XPF XPT XSU XTS XUA XXX YER ZAR ZMW ZWL".split(" ");
const COUNTRY_CURRENCY_GROUPS = {
  USD: "US AS BQ EC FM GU MH MP PA PR PW SV TC TL UM VG VI IO",
  EUR: "AD AT AX BE BL CY DE EE ES FI FR GF GP GR HR IE IT LT LU LV MC ME MF MQ MT NL PM PT RE SI SK SM TF VA YT",
  GBP: "GB GG GS IM JE",
  CHF: "CH LI", AUD: "AU CC CX HM KI NF NR TV", NZD: "NZ CK NU PN TK",
  CAD: "CA", JPY: "JP", CNY: "CN", HKD: "HK", TWD: "TW", KRW: "KR",
  INR: "IN", ILS: "IL", AED: "AE", SAR: "SA", QAR: "QA", KWD: "KW",
  BHD: "BH", OMR: "OM", JOD: "JO PS", EGP: "EG", MAD: "MA EH",
  ZAR: "ZA LS NA", TRY: "TR", RUB: "RU", UAH: "UA", PLN: "PL",
  CZK: "CZ", HUF: "HU", RON: "RO", BGN: "BG", DKK: "DK FO GL",
  NOK: "NO SJ BV", SEK: "SE", ISK: "IS", RSD: "RS", BAM: "BA",
  MKD: "MK", ALL: "AL", MDL: "MD", GEL: "GE", AMD: "AM", AZN: "AZ",
  KZT: "KZ", KGS: "KG", TJS: "TJ", TMT: "TM", UZS: "UZ",
  THB: "TH", VND: "VN", LAK: "LA", KHR: "KH", MMK: "MM", MYR: "MY",
  SGD: "SG", IDR: "ID", PHP: "PH", BND: "BN", MNT: "MN", PKR: "PK",
  BDT: "BD", LKR: "LK", NPR: "NP", BTN: "BT", MVR: "MV", AFN: "AF",
  KPW: "KP", BYN: "BY", MOP: "MO",
  IRR: "IR", IQD: "IQ", SYP: "SY", LBP: "LB", YER: "YE",
  MXN: "MX", BRL: "BR", ARS: "AR", CLP: "CL", COP: "CO", PEN: "PE",
  BOB: "BO", UYU: "UY", PYG: "PY", VES: "VE", GYD: "GY", SRD: "SR",
  BSD: "BS", BBD: "BB", BZD: "BZ", CRC: "CR", CUP: "CU", DOP: "DO",
  GTQ: "GT", HNL: "HN", HTG: "HT", JMD: "JM", NIO: "NI", PAB: "PA",
  TTD: "TT", KYD: "KY", XCD: "AI AG DM GD KN LC MS VC",
  XCG: "CW SX", AWG: "AW", BMD: "BM", FKP: "FK", GIP: "GI", SHP: "SH",
  DZD: "DZ", TND: "TN", LYD: "LY", MRU: "MR", NGN: "NG", GHS: "GH",
  XOF: "BJ BF CI GW ML NE SN TG", XAF: "CF CG CM GA GQ TD",
  KES: "KE", UGX: "UG", TZS: "TZ", RWF: "RW", BIF: "BI",
  CDF: "CD", ETB: "ET", ERN: "ER", DJF: "DJ", SOS: "SO", SSP: "SS",
  SDG: "SD", SLE: "SL", LRD: "LR", GMD: "GM", GNF: "GN", CVE: "CV",
  STN: "ST", AOA: "AO", ZMW: "ZM", ZWL: "ZW", MWK: "MW", MZN: "MZ",
  BWP: "BW", SZL: "SZ", MGA: "MG", MUR: "MU", SCR: "SC", KMF: "KM",
  FJD: "FJ", PGK: "PG", SBD: "SB", VUV: "VU", WST: "WS", TOP: "TO",
  XPF: "NC PF WF",
};
const COUNTRY_CURRENCIES = Object.fromEntries(Object.entries(COUNTRY_CURRENCY_GROUPS)
  .flatMap(([currency, codes]) => codes.split(" ").filter(Boolean).map((code) => [code, currency])));
const ISO_COUNTRY_CODES = "AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS YE YT ZA ZM ZW".split(" ");
const countryNames = new Intl.DisplayNames(["en"], { type: "region" });
const currencyNames = new Intl.DisplayNames(["en"], { type: "currency" });
const CURRENCY_SYMBOLS = {
  JPY: "¥", ILS: "₪", USD: "$", EUR: "€", GBP: "£", CHF: "Fr",
  CNY: "¥", KRW: "₩", INR: "₹", RUB: "₽", TRY: "₺", PLN: "zł",
  THB: "฿", UAH: "₴", BRL: "R$", CZK: "Kč", HUF: "Ft",
};
let countries = ISO_COUNTRY_CODES.map((code) => {
  const fallback = COUNTRY_FALLBACKS.find((item) => item[0] === code);
  return {
    code, name: (fallback?.[1] || countryNames.of(code) || code).toLocaleUpperCase(),
    timezones: fallback?.[2] || [], currency: COUNTRY_CURRENCIES[code] || "",
  };
});
let allTrips = readCache();
let selectedTripId = new URL(location.href).searchParams.get("trip");
let lookupMode = false;
let firebaseReady = false;
let lastStaticSave = Promise.resolve();
let emailDeliveryMessage = "";

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[character]);
}

function id() {
  return globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function normalized(value) {
  return String(value || "").trim().toLocaleLowerCase();
}

function normalizeCurrency(value, fallback = "EUR") {
  const code = String(value || "").trim().toUpperCase();
  return /^[A-Z]{3}$/.test(code) ? code : fallback;
}

function countryByName(name) {
  const query = normalized(name);
  return countries.find((country) => normalized(country.name) === query);
}

function defaultTripCurrency(raw) {
  const requested = String(raw.currency || raw.trip_currency || "").trim();
  if (requested) return normalizeCurrency(requested);
  const country = (raw.countries || []).map(countryByName).find(Boolean);
  return normalizeCurrency(country?.currency || raw.activity_currency, "EUR");
}

function tripId(trip) {
  return String(trip.cloud_id || trip.id || "");
}

function parseEmails(value) {
  return [...new Set(String(value || "").split(/[,;\n]/).map((email) => email.trim()).filter(Boolean))];
}

function validEmail(value) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value);
}

function readJson(key, fallback) {
  try {
    return JSON.parse(localStorage.getItem(key)) ?? fallback;
  } catch (error) {
    console.warn(`Could not read ${key}`, error);
    return fallback;
  }
}

function writeJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch (error) {
    console.warn(`Could not write ${key}`, error);
  }
}

function readCache() {
  const value = readJson(CACHE_KEY, []);
  return Array.isArray(value) ? value.map(normalizeTrip) : [];
}

function mergeCache(trip) {
  trip = normalizeTrip(trip);
  const index = allTrips.findIndex((item) => tripId(item) === tripId(trip));
  if (index >= 0) allTrips[index] = trip;
  else allTrips.push(trip);
  writeJson(CACHE_KEY, allTrips);
}

function pendingTrips() {
  const value = readJson(PENDING_KEY, {});
  return value && typeof value === "object" ? value : {};
}

function queueTrip(trip) {
  const pending = pendingTrips();
  pending[tripId(trip)] = trip;
  writeJson(PENDING_KEY, pending);
  updateSyncStatus();
}

function normalizeTrip(raw) {
  const trip = structuredClone(raw || {});
  trip.id = trip.id || trip.cloud_id || id();
  trip.cloud_id = trip.cloud_id || String(trip.id);
  trip.title = String(trip.title || "Untitled trip");
  trip.countries = Array.isArray(trip.countries) ? trip.countries : [];
  trip.currency = defaultTripCurrency(trip);
  trip.currency_customized = Boolean(trip.currency_customized);
  trip.cities = Array.isArray(trip.cities) ? trip.cities.map((city) => (
    typeof city === "string" ? { name: city, label: city, country: "", country_code: "" } : city
  )) : [];
  trip.destination = trip.destination || trip.cities.map((city) => city.name).join(" · ");
  trip.participants = Array.isArray(trip.participants) ? trip.participants : [];
  trip.timezones = Array.isArray(trip.timezones) ? trip.timezones : (trip.timezone ? [trip.timezone] : []);
  trip.timezone = trip.timezone || trip.timezones[0] || "Etc/UTC";
  trip.days = Array.isArray(trip.days) ? trip.days : [];
  trip.days.forEach((day) => {
    day.id = day.id || id();
    day.name = day.name || day.theme || "";
    day.cities = Array.isArray(day.cities) ? day.cities.map((city) => (
      typeof city === "string"
        ? trip.cities.find((candidate) => normalized(candidate.name) === normalized(city))
          || { name: city, label: city, country: trip.countries[0] || "", country_code: "JP" }
        : city
    )) : [];
    day.activities = Array.isArray(day.activities) ? day.activities : [];
    day.activities.forEach((activity) => {
      activity.id = activity.id || id();
      activity.item_type = activity.item_type || "activity";
      activity.category = activity.category || "Leisure";
      activity.projected_amount = String(activity.projected_amount || "0");
      activity.projected_currency = normalizeCurrency(activity.projected_currency, trip.currency);
      activity.lat = activity.lat ?? activity.latitude ?? null;
      activity.lon = activity.lon ?? activity.longitude ?? null;
      activity.sort_order = Number(activity.sort_order || 0);
    });
    day.activities.sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0));
  });
  trip.expenses = Array.isArray(trip.expenses) ? trip.expenses : [];
  trip.expenses.forEach((expense) => {
    expense.id = expense.id || id();
    expense.amount = String(expense.amount || "0");
    expense.currency = normalizeCurrency(expense.currency, trip.currency);
    expense.category = expense.category || "Other";
  });
  trip.updatedAt = trip.updatedAt || new Date().toISOString();
  return trip;
}

function selectedTrip() {
  return allTrips.find((trip) => tripId(trip) === String(selectedTripId));
}

function updateSyncStatus() {
  const status = document.querySelector("[data-sync-status]");
  if (!status) return;
  const pending = Object.keys(pendingTrips()).length;
  if (!navigator.onLine) {
    status.textContent = `Offline Mode${pending ? ` · ${pending} change${pending === 1 ? "" : "s"} queued` : ""}`;
    status.className = "sync-pill offline";
  } else if (pending || !firebaseReady) {
    status.textContent = pending ? `Live Sync · ${pending} queued` : "Connecting…";
    status.className = "sync-pill";
  } else {
    status.textContent = "Live Sync";
    status.className = "sync-pill live";
  }
}

function setConnectivity() {
  const offline = !navigator.onLine;
  offlineNotice.hidden = !offline;
  offlineNotice.textContent = "Offline Mode — changes stay on this device and will sync when you reconnect.";
  document.querySelectorAll("[data-online-only]").forEach((element) => {
    element.disabled = offline;
  });
  updateSyncStatus();
}

function showToast(message) {
  toast.querySelector("span").textContent = message;
  toast.hidden = false;
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => { toast.hidden = true; }, 5000);
}

function tripUrl(key) {
  const url = new URL(location.href);
  url.search = "";
  url.searchParams.set("trip", key);
  return url.toString();
}

function countryOptions(selected = "") {
  return `<option value="">Optional</option>${countries.map((country) => (
    `<option value="${escapeHtml(country.name)}"${country.name === selected ? " selected" : ""}>${escapeHtml(country.name)}</option>`
  )).join("")}`;
}

function itemTypeOptions(selected = "activity") {
  return ITEM_TYPES.map((type) => `<option value="${type}"${type === selected ? " selected" : ""}>${type[0].toUpperCase()}${type.slice(1)}</option>`).join("");
}

function chronologicalRouteStops(activities) {
  return [...activities]
    .filter((activity) => activity.lat != null && activity.lon != null)
    .sort((left, right) => (
      Number(left.is_timed === false) - Number(right.is_timed === false)
      || String(left.is_timed === false ? "99:99" : left.time || "99:99").localeCompare(
        String(right.is_timed === false ? "99:99" : right.time || "99:99")
      )
      || Number(left.sort_order || 0) - Number(right.sort_order || 0)
    ));
}

function fullGoogleRouteUrl(stops) {
  if (stops.length < 2) return "";
  const coordinates = stops.map((stop) => `${stop.lat},${stop.lon}`);
  const params = new URLSearchParams({
    api: "1",
    origin: coordinates[0],
    destination: coordinates.at(-1),
    travelmode: "walking",
  });
  if (coordinates.length > 2) params.set("waypoints", coordinates.slice(1, -1).join("|"));
  return `https://www.google.com/maps/dir/?${params}`;
}

function expenseCategoryOptions(selected = "Food") {
  return EXPENSE_CATEGORIES.map((category) => `<option${category === selected ? " selected" : ""}>${category}</option>`).join("");
}

function currencyOptions(selected = "EUR") {
  const current = normalizeCurrency(selected);
  const codes = [...new Set([current, ...ISO_CURRENCIES])].sort();
  return codes.map((code) => {
    const name = (() => {
      try { return currencyNames.of(code); } catch { return code; }
    })();
    const symbol = CURRENCY_SYMBOLS[code] || (() => {
      try {
        return new Intl.NumberFormat("en", {
          style: "currency", currency: code, currencyDisplay: "narrowSymbol",
        }).formatToParts(0).find((part) => part.type === "currency")?.value || "";
      } catch {
        return "";
      }
    })();
    return `<option value="${code}"${code === current ? " selected" : ""}>${code} — ${escapeHtml(name)}${symbol ? ` (${escapeHtml(symbol)})` : ""}</option>`;
  }).join("");
}

function cityOptionValues(trip, selected = []) {
  const selectedNames = new Set(selected.map((city) => normalized(typeof city === "string" ? city : city.name)));
  return trip.cities.map((city) => (
    `<option value="${escapeHtml(city.name)}"${selectedNames.has(normalized(city.name)) ? " selected" : ""}>${escapeHtml(city.label || city.name)}</option>`
  )).join("");
}

function renderHome() {
  root.innerHTML = `
    <section class="hero">
      <p class="eyebrow">YOUR NEXT CHAPTER STARTS HERE</p>
      <h1>More memories.<br><em>Less planning.</em></h1>
      <p>All the little details of your trip, together in one calm place — now shared across devices.</p>
      <button type="button" class="secondary small" data-load-sample>Load Sample Trip <span aria-hidden="true">→</span></button>
    </section>
    <section class="panel email-delivery-notice" data-email-delivery-notice ${emailDeliveryMessage ? "" : "hidden"}>
      <p data-email-delivery-message>${escapeHtml(emailDeliveryMessage)}</p>
      <div class="email-fallback-actions" data-email-fallback-actions></div>
    </section>
    <div class="sync-toolbar"><span class="sync-pill" data-sync-status>Connecting…</span></div>
    <section class="home-grid">
      <div class="panel">
        <p class="eyebrow">MAKE IT YOURS</p><h2>Plan a new trip</h2>
        <form class="stack" data-create-trip>
          <label>Trip name <input name="title" maxlength="200" placeholder="Our summer getaway" required></label>
          <div class="chip-picker" data-country-creator>
            <label for="country-search">Add a country</label>
            <input id="country-search" data-country-search autocomplete="off" placeholder="Type any part of a country name">
            <ul class="destination-results" data-country-results hidden></ul>
            <div class="selection-tags" data-country-tags></div>
            <p class="helper" data-country-status>Select at least one country.</p>
          </div>
          <div class="chip-picker" data-city-creator>
            <label for="city-search">Add a city</label>
            <input id="city-search" data-city-search autocomplete="off" placeholder="Select countries, then type at least two characters">
            <ul class="destination-results" data-city-results hidden></ul>
            <div class="selection-tags" data-city-tags></div>
            <p class="helper" data-city-status>Select one or more cities.</p>
          </div>
          <div class="form-grid">
            <label>Start date <input type="date" name="start_date" required></label>
            <label>End date <input type="date" name="end_date" required></label>
          </div>
          <label>Trip currency<select name="currency" data-trip-currency>${currencyOptions("EUR")}</select><span class="helper">Suggested from the first country; you can override it.</span></label>
          <div class="timezone-summary"><strong>Trip time zone</strong><p data-timezone-summary>Choose a city to derive IANA time zones automatically.</p></div>
          <label>Participant emails <textarea name="participants" rows="2" placeholder="alex@example.com, sam@example.com" required></textarea></label>
          <button type="submit">Create trip <span aria-hidden="true">→</span></button>
        </form>
      </div>
      <div class="panel">
        <p class="eyebrow">READY WHEN YOU ARE</p><h2>Your shared trips</h2>
        <div data-static-trip-list>${allTrips.length ? "" : '<p class="muted">No trips yet. Create one above or find one by email.</p>'}</div>
      </div>
    </section>
    <section class="panel trip-lookup-panel">
      <div><p class="eyebrow">PICK UP WHERE YOU LEFT OFF</p><h2>Find / Load My Trip by Email</h2>
        <p class="muted">Use the same participant email on another device.</p>
        <form data-trip-lookup><label>Participant email<div class="lookup-controls"><input name="email" type="email" autocomplete="email" placeholder="you@example.com" required><button type="submit">Find my trips</button></div></label></form>
        <p class="lookup-status" data-lookup-status role="status"></p>
      </div>
      <div class="lookup-results" data-lookup-results></div>
    </section>`;
  renderTripList();
  wireTripCreator();
  updateSyncStatus();
}

function renderTripList(matches = allTrips) {
  const container = root.querySelector("[data-static-trip-list]");
  if (!container) return;
  container.innerHTML = matches.map((trip) => `
    <a class="trip-link" href="${escapeHtml(tripUrl(tripId(trip)))}">
      <span><strong>${escapeHtml(trip.title)}</strong><small>${escapeHtml(trip.destination)} · ${escapeHtml(trip.start_date)} – ${escapeHtml(trip.end_date)}</small></span><span>☁ ↗</span>
    </a>`).join("") || '<p class="muted">No trips found.</p>';
}

function renderDashboard(trip) {
  const expenses = trip.expenses || [];
  root.innerHTML = `
    <a class="back-link" href="./">← All trips</a>
    <section class="trip-heading">
      <div><p class="eyebrow">YOUR ITINERARY · ${escapeHtml(trip.timezone)} · ${escapeHtml(trip.currency)}</p><h1>${escapeHtml(trip.title)}</h1>
        <p>${escapeHtml(trip.destination)} <span class="separator">/</span> ${formatDate(trip.start_date)} – ${formatDate(trip.end_date)}</p>
        <p>${trip.countries.map(escapeHtml).join(" · ")}</p><p class="helper">Applicable IANA zones: ${trip.timezones.map(escapeHtml).join(" · ")}</p></div>
      <div class="traveler-count">${trip.participants.length} traveler${trip.participants.length === 1 ? "" : "s"}</div>
    </section>
    <div class="sync-toolbar"><span class="sync-pill" data-sync-status>Connecting…</span></div>
    <section class="panel trip-actions">
      <div><p><button type="button" class="secondary small" data-export-calendar>Download calendar (.ics)</button></p>
        <button type="button" class="secondary small" data-refresh-weather data-online-only>Sync live weather &amp; trip data</button>
        <p class="helper" data-weather-status>${escapeHtml(trip.sync_status || "Saved cloud snapshot")}</p></div>
      <div class="trip-action-buttons"><button type="button" class="secondary" data-edit-trip>Edit trip</button><button type="button" class="danger" data-delete-trip>Delete trip</button></div>
    </section>
    <details class="panel trip-country-edit"><summary>Edit trip countries &amp; cities</summary>
      <form class="stack" data-edit-trip-destinations>${tripDestinationFields(trip)}<button type="submit">Save destinations</button></form>
    </details>
    <div class="section-title"><div><p class="eyebrow">THE JOURNEY</p><h2>Day by day</h2></div><span>${trip.days.length} days</span></div>
    <div class="day-list" data-trip-dashboard>${trip.days.map((day, index) => renderDay(trip, day, index)).join("")}</div>
    ${renderBreakdown(trip, expenses)}
  `;
  updateSyncStatus();
  wireDestinationEditor(trip);
  wirePlaceAutocompletes();
  initializeCloudRouteMaps();
}

function renderDay(trip, day, index) {
  const date = new Date(`${day.date}T12:00:00`);
  const activities = [...(day.activities || [])].sort((a, b) => (a.sort_order || 0) - (b.sort_order || 0));
  const routeStops = chronologicalRouteStops(activities);
  const googleRouteUrl = fullGoogleRouteUrl(routeStops);
  const dayExpenses = (trip.expenses || []).filter((expense) => expense.day_date === day.date);
  const dailyTotals = totals(dayExpenses, "currency");
  const projected = activities.filter((item) => Number(item.projected_amount) > 0);
  return `
    <article class="day-card" data-day-id="${escapeHtml(day.id)}">
      <div class="day-top">
        <div class="date-block"><span>DAY ${index + 1}</span><strong>${date.toLocaleDateString(undefined, { day: "2-digit" })}</strong><span>${date.toLocaleDateString(undefined, { month: "short", year: "numeric" }).toUpperCase()}</span></div>
        <div class="day-heading"><span class="weekday">${date.toLocaleDateString(undefined, { weekday: "long" })} · ${escapeHtml(day.country || "—")}</span>
          <h3>${escapeHtml(day.name || day.cities?.map((city) => city.name).join(" → ") || "Add a city")}</h3>
          <p class="route-indicator">${(day.cities || []).map((city) => escapeHtml(city.name)).join(" → ")}${day.cities?.length > 1 ? ` · ${day.cities.length} cities` : ""}</p></div>
        <span class="weather">${escapeHtml(day.weather_summary || "—")}</span>
      </div>
      <div class="timeline">${activities.map((activity) => `
        <div class="timeline-item"><time>${escapeHtml(activity.is_timed === false ? "Any time" : activity.time || "Any time")}</time><span class="timeline-dot"></span><strong>${escapeHtml(activity.title)}</strong>
          <span class="item-kind item-${escapeHtml(activity.item_type)}">${escapeHtml(activity.item_type)}</span>${activity.city_tag ? `<span class="city-indicator">${escapeHtml(activity.city_tag)}</span>` : ""}</div>`).join("") || '<p class="muted">Nothing planned yet. Add an activity below.</p>'}
      </div>
      <div class="drawers">
        <details><summary>Logistics &amp; Stay</summary><div class="drawer-content">
          ${ITEM_TYPES.map((type) => renderActivityGroup(trip, day, type, activities.filter((item) => item.item_type === type))).join("")}
          <details class="nested"><summary>Add itinerary item</summary>${activityForm(trip, day)}</details>
          <details class="nested"><summary>Edit day</summary>${dayForm(trip, day)}</details>
        </div></details>
        <details><summary>Navigate &amp; Explore</summary><div class="drawer-content">
          ${day.destination_brief ? `<div><strong>Know Before You Go</strong><p>${escapeHtml(day.destination_brief)}</p></div>` : ""}
          ${day.packing_tip ? `<p><strong>Packing tip:</strong> ${escapeHtml(day.packing_tip)}</p>` : ""}
          ${renderRoutes(day, activities)}
        </div></details>
        <details><summary>Contacts</summary><div class="drawer-content">
          ${activities.map((activity) => `<p><strong>${escapeHtml(activity.title)}</strong> · ${activity.phone ? `<a href="tel:${escapeHtml(activity.phone.replace(/[^\d+]/g, ""))}">${escapeHtml(activity.phone)}</a>` : "—"}${activity.website ? ` · <a href="${safeUrl(activity.website)}" target="_blank" rel="noopener">Website ↗</a>` : ""}</p>`).join("") || '<p class="muted">No venue contacts yet.</p>'}
          ${(trip.participants || []).map((email) => `<p><a href="mailto:${encodeURIComponent(email).replace("%40", "@")}">${escapeHtml(email)}</a></p>`).join("") || "<p>Participants: —</p>"}
        </div></details>
        <details><summary>Expenses</summary><div class="drawer-content">
          ${dayExpenses.map((expense) => `<div class="detail-item"><strong>${escapeHtml(expense.title)}</strong><p>${escapeHtml(expense.category)} · ${escapeHtml(expense.currency)} ${Number(expense.amount).toFixed(2)} · paid by ${escapeHtml(expense.paid_by || "—")}</p>
            <details class="nested"><summary>Edit</summary>${expenseForm(trip, day, expense)}<button class="danger" type="button" data-delete-expense="${escapeHtml(expense.id)}">Delete expense</button></details></div>`).join("") || '<p class="muted">No expenses for this day yet.</p>'}
          ${Object.entries(dailyTotals).map(([currency, amount]) => `<p><strong>Daily total: ${escapeHtml(currency)} ${amount.toFixed(2)}</strong></p>`).join("")}
          ${projected.length ? `<p><strong>Projected item total: ${projected.map((item) => Number(item.projected_amount)).reduce((a, b) => a + b, 0).toFixed(2)} ${escapeHtml(projected[0].projected_currency)}</strong></p>` : ""}
          <details class="nested"><summary>Add expense</summary>${expenseForm(trip, day)}</details>
        </div></details>
      </div>
      <section class="daily-route" data-daily-route data-day-id="${escapeHtml(day.id)}">
        <div class="daily-route-heading"><div><p class="eyebrow">TODAY'S ROUTE</p><h3>Daily route map</h3></div>${googleRouteUrl ? `<a class="button-link route-button" href="${escapeHtml(googleRouteUrl)}" target="_blank" rel="noopener noreferrer">Open full route in Google Maps ↗</a>` : ""}</div>
        ${routeStops.length
          ? `<ol class="route-strip">${routeStops.map((stop, position) => `<li><span>${position + 1}</span><strong>${escapeHtml(stop.is_timed === false ? "Any time" : stop.time || "Any time")}</strong> ${escapeHtml(stop.title)}</li>`).join("")}</ol><div class="route-map" data-route-map role="region" aria-label="Chronological route map for ${escapeHtml(day.date)}"></div><p class="helper route-map-status" data-route-status></p>`
          : '<p class="route-placeholder">Add locations or GPS pins to see your daily route map.</p>'}
      </section>
    </article>`;
}

function renderActivityGroup(trip, day, type, activities) {
  return `<div class="category-heading"><h4>${type[0].toUpperCase()}${type.slice(1)}s</h4></div>
    ${activities.map((activity) => `<div class="detail-item"><div><strong>${escapeHtml(activity.title)}</strong>
      <p>${escapeHtml(activity.category)} · Place: ${escapeHtml(activity.location || "—")}</p>
      <p>Address: ${escapeHtml(activity.address || "—")}</p><p>Phone: ${escapeHtml(activity.phone || "—")}</p>
      <p>Website: ${activity.website ? `<a href="${safeUrl(activity.website)}" target="_blank" rel="noopener">${escapeHtml(activity.website)}</a>` : "—"}</p>
      ${activity.check_in_date || activity.check_out_date ? `<p>Stay: ${escapeHtml(activity.check_in_date || "—")} → ${escapeHtml(activity.check_out_date || "—")}</p>` : ""}
      <p>Projected: ${escapeHtml(activity.projected_currency)} ${Number(activity.projected_amount).toFixed(2)}</p>
      <p>Confirmation: ${escapeHtml(activity.confirmation_code || "—")}</p><p>Notes: ${escapeHtml(activity.notes || "—")}</p></div>
      <div class="item-actions"><button class="secondary small icon-button" type="button" data-move-item="${escapeHtml(activity.id)}" data-direction="-1">↑</button><button class="secondary small icon-button" type="button" data-move-item="${escapeHtml(activity.id)}" data-direction="1">↓</button></div>
      <details class="nested"><summary>Edit</summary>${activityForm(trip, day, activity)}<button class="danger" type="button" data-delete-item="${escapeHtml(activity.id)}">Delete item</button></details></div>`).join("") || `<p class="muted empty-state">No ${escapeHtml(type)} items yet.</p>`}`;
}

const cloudRouteMaps = new Map();

function initializeCloudRouteMaps() {
  const trip = selectedTrip();
  if (!trip) return;
  root.querySelectorAll("[data-daily-route]").forEach((container) => {
    if (cloudRouteMaps.has(container)) return;
    const day = trip.days.find((item) => String(item.id) === container.dataset.dayId);
    const stops = chronologicalRouteStops(day?.activities || []);
    const mapElement = container.querySelector("[data-route-map]");
    const status = container.querySelector("[data-route-status]");
    if (!mapElement || !stops.length) return;
    if (!window.L) {
      if (status) status.textContent = "Map unavailable. The ordered route remains available above.";
      return;
    }
    const map = window.L.map(mapElement, { scrollWheelZoom: false });
    const points = stops.map((stop) => [Number(stop.lat), Number(stop.lon)]);
    const tiles = window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
    }).addTo(map);
    tiles.on("tileerror", () => {
      if (status) status.textContent = "Map tiles are unavailable. Follow the ordered route above or open Google Maps.";
    });
    stops.forEach((stop, index) => {
      const marker = window.L.marker(points[index], {
        icon: window.L.divIcon({
          className: "route-marker",
          html: `<span>${index + 1}</span>`,
          iconSize: [30, 30],
          iconAnchor: [15, 30],
        }),
      }).addTo(map);
      const popup = document.createElement("div");
      const heading = document.createElement("strong");
      heading.textContent = `${index + 1}. ${stop.is_timed === false ? "Any time" : stop.time || "Any time"} · ${stop.title}`;
      const detail = document.createElement("p");
      detail.textContent = stop.address || stop.location || "Pinned location";
      const links = document.createElement("p");
      const location = `${stop.lat},${stop.lon}`;
      [
        ["Google Maps ↗", `https://www.google.com/maps/search/?${new URLSearchParams({ api: "1", query: location })}`],
        ["Waze ↗", `https://waze.com/ul?${new URLSearchParams({ q: location, navigate: "yes" })}`],
      ].forEach(([label, href]) => {
        const link = document.createElement("a");
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = label;
        links.append(link);
      });
      popup.append(heading, detail, links);
      marker.bindPopup(popup);
    });
    if (points.length > 1) {
      window.L.polyline(points, { color: "#c97855", weight: 4, opacity: 0.9 }).addTo(map);
      map.fitBounds(window.L.latLngBounds(points), { padding: [28, 28], maxZoom: 15 });
    } else {
      map.setView(points[0], 14);
    }
    if (!navigator.onLine && status) {
      status.textContent = "Offline — map tiles may be unavailable; the ordered route remains above.";
    }
    requestAnimationFrame(() => map.invalidateSize());
    cloudRouteMaps.set(container, map);
  });
}

root.addEventListener("toggle", (event) => {
  if (!event.target.open) return;
  requestAnimationFrame(() => {
    initializeCloudRouteMaps();
    event.target.closest(".day-card")?.querySelectorAll("[data-daily-route]").forEach((container) => {
      cloudRouteMaps.get(container)?.invalidateSize();
    });
  });
}, true);

function activityForm(trip, day, activity = null) {
  const value = activity || {};
  return `<form class="stack" data-activity-form data-day-id="${escapeHtml(day.id)}" data-activity-id="${escapeHtml(value.id || "")}">
    <div class="form-grid item-form-grid">
      <label class="wide">Title <span class="required-mark">*</span><input name="title" maxlength="200" value="${escapeHtml(value.title || "")}" required></label>
      <label>Item type<select name="item_type" data-item-type>${itemTypeOptions(value.item_type)}</select></label>
      <label>Time <span class="optional-label">Optional</span><input name="time" type="time" value="${escapeHtml(value.time || "")}"></label>
      <label>City / route tag<select name="city_tag"><option value="">Between cities / no tag</option>${(day.cities || []).map((city) => `<option value="${escapeHtml(city.name)}"${city.name === value.city_tag ? " selected" : ""}>${escapeHtml(city.label || city.name)}</option>`).join("")}</select></label>
      <div class="place-autocomplete"><label>Place<span class="place-input-wrap"><input name="location" maxlength="200" value="${escapeHtml(value.location || "")}" autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false"><button type="button" class="gps-button" data-use-current-location aria-label="Use my current location" title="Use my current location">📍</button></span></label>
        <ul class="place-results destination-results" data-place-results role="listbox" hidden></ul>
        <p class="place-status helper">Type a venue or branch; free text is always supported.</p>
        <input type="hidden" name="lat" value="${escapeHtml(value.lat ?? value.latitude ?? "")}">
        <input type="hidden" name="lon" value="${escapeHtml(value.lon ?? value.longitude ?? "")}">
      </div>
      <label>Expense category<select name="category">${EXPENSE_CATEGORIES.concat(["Activity", "Admin", "Restaurant", "Rental", "Shopping"]).map((category) => `<option${category === value.category ? " selected" : ""}>${category}</option>`).join("")}</select></label>
      <label>Projected cost<input name="projected_amount" type="number" min="0" step="0.01" value="${escapeHtml(value.projected_amount || "")}"></label>
      <label>Currency<select name="projected_currency">${currencyOptions(value.projected_currency || trip.currency)}</select></label>
      <label class="wide">Notes<textarea name="notes" rows="2">${escapeHtml(value.notes || "")}</textarea></label>
    </div>
    <details class="more-details optional-details"${["accommodation", "rental"].includes(value.item_type) ? " open" : ""}><summary>More details (optional)</summary><div class="form-grid">
      <label>Address<input name="address" value="${escapeHtml(value.address || "")}"></label><label>Phone<input name="phone" type="tel" value="${escapeHtml(value.phone || "")}"></label>
      <label>Website<input name="website" inputmode="url" value="${escapeHtml(value.website || "")}" placeholder="https://"></label><label>Confirmation code<input name="confirmation_code" value="${escapeHtml(value.confirmation_code || "")}"></label>
      <label data-stay-field>Check-in<input name="check_in_date" type="date" min="${escapeHtml(trip.start_date)}" max="${escapeHtml(trip.end_date)}" value="${escapeHtml(value.check_in_date || "")}"></label>
      <label data-stay-field>Check-out<input name="check_out_date" type="date" min="${escapeHtml(trip.start_date)}" max="${escapeHtml(trip.end_date)}" value="${escapeHtml(value.check_out_date || "")}"></label>
    </div></details><button type="submit">${activity ? "Save item" : "Add item"}</button>
  </form>`;
}

function dayForm(trip, day) {
  return `<form class="stack" data-day-form data-day-id="${escapeHtml(day.id)}">
    <label>Day name <span class="optional-label">Optional</span><input name="theme" value="${escapeHtml(day.name || day.theme || "")}"></label>
    <label>Cities for this day<select name="cities" multiple size="${Math.min(5, Math.max(2, trip.cities.length))}">${cityOptionValues(trip, day.cities)}</select><small>Use Ctrl/Cmd to select multiple cities.</small></label>
    <label>Primary country<select name="country">${countryOptions(day.country)}</select></label><button type="submit">Save day</button></form>`;
}

function expenseForm(trip, day, expense = null) {
  const value = expense || {};
  return `<form class="stack" data-expense-form data-day-id="${escapeHtml(day.id)}" data-expense-id="${escapeHtml(value.id || "")}">
    <div class="form-grid"><label>Title<input name="title" required value="${escapeHtml(value.title || "")}"></label>
      <label>Date<input name="day_date" type="date" min="${trip.start_date}" max="${trip.end_date}" value="${escapeHtml(value.day_date || day.date)}" required></label>
      <label>Amount<input name="amount" type="number" min="0.01" step="0.01" required value="${escapeHtml(value.amount || "")}"></label>
      <label>Currency<select name="currency" required>${currencyOptions(value.currency || trip.currency)}</select></label>
      <label>Category<select name="category">${expenseCategoryOptions(value.category)}</select></label>
      <label>Paid by<input name="paid_by" value="${escapeHtml(value.paid_by || "")}"></label></div><button type="submit">${expense ? "Save expense" : "Add expense"}</button></form>`;
}

function tripDestinationFields(trip) {
  return `<div class="chip-picker" data-country-editor>
      <label>Add a country<input data-country-search autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" placeholder="Type any part of a country name"></label>
      <ul class="destination-results" data-country-results role="listbox" hidden></ul><div class="selection-tags" data-country-tags></div>
      <p class="helper" data-country-status>Select at least one country.</p>
    </div>
    <div class="chip-picker" data-city-editor>
      <label>Add a city<input data-city-search autocomplete="off" role="combobox" aria-autocomplete="list" aria-expanded="false" placeholder="Select countries, then search for a city"></label>
      <ul class="destination-results" data-city-results role="listbox" hidden></ul><div class="selection-tags" data-city-tags></div>
      <p class="helper" data-city-status>Select one or more cities.</p>
    </div>
    <div class="form-grid"><label>Start date<input name="start_date" type="date" value="${trip.start_date}" required></label><label>End date<input name="end_date" type="date" value="${trip.end_date}" required></label></div>
    <label>Trip currency<select name="currency" data-trip-currency>${currencyOptions(trip.currency)}</select><span class="helper">New costs use this currency; existing costs keep their own currencies.</span></label>
    <div class="timezone-summary"><strong>Trip time zone</strong><p data-timezone-summary>${escapeHtml(trip.timezones.join(", "))}</p></div>
    <p class="helper">Removing a country removes cities that no longer belong to the trip. Time zones are recalculated on save.</p>`;
}

function totals(items, key) {
  return items.reduce((result, item) => {
    const currency = normalizeCurrency(item[key]);
    result[currency] = (result[currency] || 0) + Number(item.amount || 0);
    return result;
  }, {});
}

function renderBreakdown(trip) {
  const rows = [];
  EXPENSE_CATEGORIES.forEach((category) => {
    const values = totals(trip.expenses.filter((expense) => expense.category === category), "currency");
    Object.entries(values).forEach(([currency, amount]) => rows.push({ category, currency, amount }));
  });
  const projected = {};
  trip.days.flatMap((day) => day.activities).forEach((item) => {
    const key = `${item.item_type}|${item.projected_currency}`;
    projected[key] = (projected[key] || 0) + Number(item.projected_amount || 0);
  });
  return `<section class="panel breakdown"><p class="eyebrow">THE BIG PICTURE</p><h2>Expense breakdown</h2>
    ${rows.map((row) => `<div class="breakdown-row"><span>${escapeHtml(row.category)}</span><strong>${escapeHtml(row.currency)} ${row.amount.toFixed(2)}</strong></div>`).join("") || '<p class="muted">Add an expense to see your breakdown.</p>'}
    ${Object.entries(projected).filter(([, amount]) => amount > 0).map(([key, amount]) => {
      const [type, currency] = key.split("|");
      return `<div class="breakdown-row"><span>Projected ${escapeHtml(type)}</span><strong>${escapeHtml(currency)} ${amount.toFixed(2)}</strong></div>`;
    }).join("")}<p class="helper">Recorded and projected totals are grouped separately by category and currency; currencies are not converted.</p></section>`;
}

function safeUrl(value) {
  try {
    const url = new URL(value, location.href);
    return ["http:", "https:"].includes(url.protocol) ? escapeHtml(url.href) : "#";
  } catch {
    return "#";
  }
}

function renderRoutes(day, activities) {
  let previous = "";
  return activities.map((activity) => {
    const place = activity.address || activity.location || activity.title;
    const navigationPlace = activity.lat != null && activity.lon != null
      ? `${activity.lat},${activity.lon}` : place;
    const google = `https://www.google.com/maps/search/?api=1&query=${encodeURIComponent(navigationPlace)}`;
    const waze = `https://waze.com/ul?q=${encodeURIComponent(navigationPlace)}`;
    const directions = previous ? `<p><strong>From previous stop:</strong> ${escapeHtml(previous.label)}</p><a href="https://www.google.com/maps/dir/?api=1&origin=${encodeURIComponent(previous.place)}&destination=${encodeURIComponent(navigationPlace)}" target="_blank" rel="noopener">Google directions ↗</a><a href="https://waze.com/ul?navigate=yes&from=${encodeURIComponent(previous.place)}&to=${encodeURIComponent(navigationPlace)}" target="_blank" rel="noopener">Waze directions ↗</a>` : "";
    previous = { place: navigationPlace, label: place };
    return `<div class="detail-item"><strong>${escapeHtml(activity.title)}</strong><p>${escapeHtml(place)}</p><a href="${google}" target="_blank" rel="noopener">Google Maps ↗</a> <a href="${waze}" target="_blank" rel="noopener">Waze ↗</a>${directions}</div>`;
  }).join("") || '<p class="muted">Add itinerary items to build navigation links.</p>';
}

function formatDate(value) {
  if (!value) return "";
  return new Date(`${value}T12:00:00`).toLocaleDateString(undefined, { day: "2-digit", month: "short", year: "numeric" });
}

function makeDays(start, end) {
  const days = [];
  const cursor = new Date(`${start}T12:00:00`);
  const last = new Date(`${end}T12:00:00`);
  while (cursor <= last && days.length < 366) {
    days.push({ id: id(), date: cursor.toISOString().slice(0, 10), city: "", cities: [], country: "", name: "", theme: "", activities: [], weather_summary: "", packing_tip: "", destination_brief: "" });
    cursor.setDate(cursor.getDate() + 1);
  }
  return days;
}

const destinationStates = new WeakMap();

function cityIdentity(city) {
  return [city.country_code || city.country, city.region, city.name].map(normalized).join("|");
}

function destinationTimezones(state) {
  return [...new Set(state.selectedCities.map((city) => city.timezone).filter(Boolean)
    .concat(state.selectedCountries.flatMap((country) => country.timezones || [])))];
}

function wireDestinationPicker(form, initial = {}) {
  const state = {
    selectedCountries: (initial.countries || []).map((name) => countryByName(name)).filter(Boolean),
    selectedCities: structuredClone(initial.cities || []),
    currencyManual: Boolean(initial.preserveCurrency),
  };
  destinationStates.set(form, state);
  const countryInput = form.querySelector("[data-country-search]");
  const cityInput = form.querySelector("[data-city-search]");
  const countryResults = form.querySelector("[data-country-results]");
  const cityResults = form.querySelector("[data-city-results]");
  const currencyInput = form.querySelector("[data-trip-currency]");
  let cityTimer;
  let cityController;
  let sequence = 0;

  function render() {
    form.querySelector("[data-country-tags]").innerHTML = state.selectedCountries.map((country, index) =>
      `<span class="selection-tag">${escapeHtml(country.name)} <button type="button" data-remove-country="${index}" aria-label="Remove ${escapeHtml(country.name)}">×</button></span>`).join("");
    form.querySelector("[data-city-tags]").innerHTML = state.selectedCities.map((city, index) =>
      `<span class="selection-tag">${escapeHtml(city.label || city.name)} <button type="button" data-remove-city="${index}" aria-label="Remove ${escapeHtml(city.name)}">×</button></span>`).join("");
    form.querySelector("[data-country-status]").textContent = state.selectedCountries.length
      ? `${state.selectedCountries.length} countr${state.selectedCountries.length === 1 ? "y" : "ies"} selected.`
      : "Select at least one country.";
    form.querySelector("[data-city-status]").textContent = state.selectedCities.length
      ? `${state.selectedCities.length} ${state.selectedCities.length === 1 ? "city" : "cities"} selected.`
      : "Select countries, then search for one or more cities.";
    const zones = destinationTimezones(state);
    form.querySelector("[data-timezone-summary]").textContent = zones.length
      ? `${zones[0]} (primary). Applicable zones: ${zones.join(", ")}.`
      : "Choose a city to derive IANA time zones automatically.";
    if (currencyInput && !state.currencyManual && state.selectedCountries.length) {
      if (state.selectedCountries[0].currency) currencyInput.value = state.selectedCountries[0].currency;
    }
    countryInput.setCustomValidity(state.selectedCountries.length ? "" : "Select at least one country.");
    cityInput.setCustomValidity(state.selectedCities.length ? "" : "Select at least one city.");
  }

  function searchCountries() {
    const query = normalized(countryInput.value);
    const matches = countries.filter((country) => normalized(country.name).includes(query)
      && !state.selectedCountries.some((selected) => selected.code === country.code)).slice(0, 20);
    countryResults.innerHTML = matches.map((country, index) =>
      `<li role="option" data-add-country="${index}">${escapeHtml(country.name)}</li>`).join("");
    countryResults.hidden = !query || !matches.length;
    countryResults._matches = matches;
    countryInput.setAttribute("aria-expanded", String(!countryResults.hidden));
  }

  async function searchCities() {
    const query = cityInput.value.trim();
    clearTimeout(cityTimer);
    cityController?.abort();
    const requestId = ++sequence;
    cityResults.hidden = true;
    if (query.length < 2 || !state.selectedCountries.length) {
      render();
      return;
    }
    cityTimer = setTimeout(async () => {
      if (!navigator.onLine) {
        form.querySelector("[data-city-status]").textContent = "Offline — existing cities remain available.";
        return;
      }
      cityController = new AbortController();
      form.querySelector("[data-city-status]").textContent = "Searching cities…";
      const searches = state.selectedCountries.map(async (country) => {
        const params = new URLSearchParams({ name: query, count: "10", language: "en", format: "json", countryCode: country.code });
        const response = await fetch(`https://geocoding-api.open-meteo.com/v1/search?${params}`, { signal: cityController.signal });
        if (!response.ok) return [];
        const payload = await response.json();
        return (payload.results || []).filter((result) => result.country_code === country.code).map((result) => ({
          name: result.name, region: result.admin1 || "", country: country.name,
          country_code: result.country_code || country.code,
          label: [result.name, result.admin1, result.country].filter((value, index, list) => value && list.indexOf(value) === index).join(", "),
          timezone: result.timezone || country.timezones?.[0] || "", latitude: result.latitude, longitude: result.longitude,
        }));
      });
      try {
        const allMatches = (await Promise.all(searches)).flat();
        if (requestId !== sequence) return;
        const seen = new Set();
        const matches = allMatches.filter((city) => {
          const key = cityIdentity(city);
          if (seen.has(key) || state.selectedCities.some((selected) => cityIdentity(selected) === key)) return false;
          seen.add(key);
          return true;
        }).slice(0, 20);
        cityResults.innerHTML = matches.map((city, index) =>
          `<li role="option" data-add-city="${index}">${escapeHtml(city.label)}</li>`).join("");
        cityResults._matches = matches;
        cityResults.hidden = !matches.length;
        cityInput.setAttribute("aria-expanded", String(Boolean(matches.length)));
        form.querySelector("[data-city-status]").textContent = matches.length
          ? `${matches.length} matching cities.`
          : "No matching cities in the selected countries.";
      } catch (error) {
        if (error.name !== "AbortError" && requestId === sequence) {
          form.querySelector("[data-city-status]").textContent = "City search unavailable; existing selections are saved.";
        }
      }
    }, 350);
  }

  countryInput.addEventListener("input", searchCountries);
  cityInput.addEventListener("input", searchCities);
  currencyInput?.addEventListener("change", () => { state.currencyManual = true; });
  form.addEventListener("click", (event) => {
    const addCountry = event.target.closest("[data-add-country]");
    const addCity = event.target.closest("[data-add-city]");
    const removeCountry = event.target.closest("[data-remove-country]");
    const removeCity = event.target.closest("[data-remove-city]");
    if (addCountry) {
      const country = countryResults._matches?.[Number(addCountry.dataset.addCountry)];
      if (country && !state.selectedCountries.some((item) => item.code === country.code)) state.selectedCountries.push(country);
      countryInput.value = "";
      countryResults.hidden = true;
    } else if (addCity) {
      const city = cityResults._matches?.[Number(addCity.dataset.addCity)];
      if (city && !state.selectedCities.some((item) => cityIdentity(item) === cityIdentity(city))) state.selectedCities.push(city);
      cityInput.value = "";
      cityResults.hidden = true;
    } else if (removeCountry) {
      const [removed] = state.selectedCountries.splice(Number(removeCountry.dataset.removeCountry), 1);
      state.selectedCities = state.selectedCities.filter((city) =>
        state.selectedCountries.some((country) => city.country_code
          ? city.country_code === country.code
          : normalized(city.country) === normalized(country.name)));
      if (removed) form.querySelector("[data-city-status]").textContent = `Cities outside the selected countries were removed.`;
    } else if (removeCity) {
      state.selectedCities.splice(Number(removeCity.dataset.removeCity), 1);
    } else {
      return;
    }
    render();
  });
  render();
  return state;
}

function wireDestinationEditor(trip) {
  const form = root.querySelector("[data-edit-trip-destinations]");
  if (!form) return;
  wireDestinationPicker(form, {
    countries: trip.countries,
    cities: trip.cities,
    preserveCurrency: trip.currency_customized,
  });
}

function wireTripCreator() {
  const form = root.querySelector("[data-create-trip]");
  const state = wireDestinationPicker(form);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const values = new FormData(form);
    const participants = parseEmails(values.get("participants"));
    const start = String(values.get("start_date"));
    const end = String(values.get("end_date"));
    if (!state.selectedCountries.length || !state.selectedCities.length) return showToast("Select at least one country and city.");
    if (!participants.length || participants.some((email) => !validEmail(email))) return showToast("Enter valid participant email addresses.");
    if (end < start || ((new Date(end) - new Date(start)) / 86400000) > 365) return showToast("Trip dates must cover 1 to 366 days.");
    const tripRef = push(ref(database, "trips"));
    const timezones = destinationTimezones(state);
    const days = makeDays(start, end).map((day) => ({
      ...day, city: state.selectedCities[0].name, cities: [state.selectedCities[0]], country: state.selectedCities[0].country,
    }));
    const trip = normalizeTrip({
      id: tripRef.key, cloud_id: tripRef.key, title: String(values.get("title")).trim(),
      destination: state.selectedCities.map((city) => city.name).join(" · "), countries: state.selectedCountries.map((country) => country.name),
      currency: normalizeCurrency(values.get("currency"), state.selectedCountries[0].currency),
      currency_customized: state.currencyManual,
      cities: state.selectedCities, start_date: start, end_date: end, timezone: timezones[0] || "Etc/UTC",
      timezones: timezones.length ? timezones : ["Etc/UTC"], participants, days, expenses: [],
      source: "github-pages", updatedAt: new Date().toISOString(),
    });
    await saveTrip(trip, true);
    selectedTripId = tripId(trip);
    history.pushState(null, "", tripUrl(selectedTripId));
    renderDashboard(trip);
    await sendStaticConfirmation(trip);
  });
}

async function saveTrip(trip, replace = false) {
  trip = normalizeTrip(trip);
  trip.updatedAt = new Date().toISOString();
  mergeCache(trip);
  if (navigator.onLine) {
    lastStaticSave = lastStaticSave.then(async () => {
      try {
        const tripRef = ref(database, `trips/${tripId(trip)}`);
        await set(tripRef, trip);
        const pending = pendingTrips();
        delete pending[tripId(trip)];
        writeJson(PENDING_KEY, pending);
        firebaseReady = true;
        updateSyncStatus();
      } catch (error) {
        queueTrip(trip);
        showToast("Saved offline; Firebase sync failed.");
        console.error("Firebase save failed", error);
      }
    });
    await lastStaticSave;
  } else {
    queueTrip(trip);
    showToast("Saved in Offline Mode. It will sync after reconnection.");
  }
  renderDashboardIfSelected(trip);
  return trip;
}

function renderDashboardIfSelected(trip) {
  if (tripId(trip) === String(selectedTripId)) renderDashboard(selectedTrip());
}

async function flushPending() {
  const pending = pendingTrips();
  for (const trip of Object.values(pending)) {
    try {
      if (trip.deleted) await remove(ref(database, `trips/${tripId(trip)}`));
      else await set(ref(database, `trips/${tripId(trip)}`), normalizeTrip(trip));
      delete pending[tripId(trip)];
    } catch (error) {
      console.warn("Could not flush queued trip", error);
      break;
    }
  }
  writeJson(PENDING_KEY, pending);
  updateSyncStatus();
}

async function loadCountries() {
  countries.sort((a, b) => a.name.localeCompare(b.name));
}

async function refreshWeather(trip) {
  setStaticStatus("Refreshing weather and destination summaries…");
  for (const day of trip.days) {
    const city = day.cities?.[0] || trip.cities[0];
    if (!city) continue;
    try {
      const params = new URLSearchParams({ name: city.name, count: "1", language: "en", format: "json" });
      const geoResponse = await fetch(`https://geocoding-api.open-meteo.com/v1/search?${params}`);
      if (!geoResponse.ok) throw new Error(`Geocoding HTTP ${geoResponse.status}`);
      const location = (await geoResponse.json()).results?.[0];
      if (!location) throw new Error("No location result");
      const weatherParams = new URLSearchParams({
        latitude: location.latitude, longitude: location.longitude,
        daily: "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        timezone: "auto", start_date: day.date, end_date: day.date,
      });
      const response = await fetch(`https://api.open-meteo.com/v1/forecast?${weatherParams}`);
      if (!response.ok) throw new Error(`Weather HTTP ${response.status}`);
      const daily = (await response.json()).daily;
      if (daily?.time?.length) {
        day.weather_summary = `${daily.temperature_2m_min[0]}–${daily.temperature_2m_max[0]}°C, precipitation ${daily.precipitation_probability_max[0]}%`;
        day.packing_tip = Number(daily.precipitation_probability_max[0]) >= 40 ? "Pack rain protection and a light waterproof layer." : "Bring comfortable layers and check conditions before heading out.";
      }
    } catch (error) {
      day.weather_summary = "Forecast unavailable";
      day.packing_tip ||= "Check a local forecast before travel.";
      console.warn("Weather refresh failed", error);
    }
    if (!day.destination_brief) {
      try {
        const response = await fetch(`https://en.wikipedia.org/api/rest_v1/page/summary/${encodeURIComponent(city.name)}`);
        if (response.ok) {
          const payload = await response.json();
          day.destination_brief = payload.extract || "";
          day.brief_source_url = payload.content_urls?.desktop?.page || "";
        }
      } catch (error) {
        day.destination_brief = `Explore ${city.name}; verify current visitor information before travel.`;
      }
    }
  }
  trip.sync_status = "Live data refreshed";
  await saveTrip(trip);
  showToast("Weather and destination summaries refreshed.");
}

function setStaticStatus(message) {
  const status = root.querySelector("[data-weather-status]");
  if (status) status.textContent = message;
}

function exportCalendar(trip) {
  const stamp = (value) => new Date(value).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const escapeIcs = (value) => String(value || "").replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/,/g, "\\,").replace(/;/g, "\\;");
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//TripSync//Cloud Itinerary//EN", "CALSCALE:GREGORIAN", `X-WR-CALNAME:${escapeIcs(trip.title)}`];
  trip.days.forEach((day) => day.activities.forEach((activity) => {
    const allDay = !activity.time || activity.is_timed === false;
    const start = allDay ? `${day.date.replace(/-/g, "")}` : `${day.date.replace(/-/g, "")}T${activity.time.replace(":", "")}00`;
    lines.push("BEGIN:VEVENT", `UID:${activity.id || id()}@tripsync.local`, `DTSTAMP:${stamp(new Date())}`, `${allDay ? "DTSTART;VALUE=DATE" : "DTSTART"}:${start}`, `SUMMARY:${escapeIcs(activity.title)}`, `LOCATION:${escapeIcs(activity.address || activity.location || "")}`, `DESCRIPTION:${escapeIcs(activity.notes || "")}`, "END:VEVENT");
  }));
  lines.push("END:VCALENDAR");
  const blob = new Blob([lines.join("\r\n")], { type: "text/calendar;charset=utf-8" });
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = `tripsync-trip-${tripId(trip)}.ics`;
  link.click();
  URL.revokeObjectURL(link.href);
}

function confirmationPayload(trip) {
  return {
    id: tripId(trip),
    title: trip.title,
    destination: trip.destination,
    countries: trip.countries,
    cities: trip.cities,
    start_date: trip.start_date,
    end_date: trip.end_date,
    timezone: trip.timezone,
    timezones: trip.timezones,
    currency: trip.currency,
    recipients: trip.participants,
    dashboard_url: tripUrl(tripId(trip)),
  };
}

function showEmailDeliveryFallback(trip, message) {
  emailDeliveryMessage = message;
  renderDashboardIfSelected(trip);
  const notice = root.querySelector("[data-email-delivery-notice]");
  const actions = root.querySelector("[data-email-fallback-actions]");
  if (!notice || !actions) return;
  notice.hidden = false;
  const subject = `TripSync: ${trip.title}`;
  const body = [
    `Your trip "${trip.title}" is ready.`,
    `Dates: ${trip.start_date} to ${trip.end_date}`,
    `Places: ${trip.destination}`,
    `Open: ${tripUrl(tripId(trip))}`,
  ].join("\n\n");
  const mailto = document.createElement("a");
  mailto.className = "button-link";
  mailto.href = `mailto:${trip.participants.map(encodeURIComponent).join(",")}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
  mailto.textContent = "Open email draft";
  const calendar = document.createElement("button");
  calendar.type = "button";
  calendar.className = "secondary small";
  calendar.textContent = "Download .ics fallback";
  calendar.addEventListener("click", () => exportCalendar(trip));
  actions.replaceChildren(mailto, calendar);
}

async function sendStaticConfirmation(trip) {
  const payload = confirmationPayload(trip);
  const configuredApi = String(emailDeliveryConfig.apiUrl || "").trim();
  const localApi = ["localhost", "127.0.0.1"].includes(location.hostname)
    ? "http://127.0.0.1:8000/api/trips/send-confirmation"
    : "";
  const endpoints = [
    ["backend", configuredApi || localApi],
    ["webhook", String(emailDeliveryConfig.webhookUrl || "").trim()],
  ].filter(([, endpoint]) => endpoint);
  for (const [kind, endpoint] of endpoints) {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 5000);
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      const result = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(result.detail || `HTTP ${response.status}`);
      if (result.status === "sent" || kind === "webhook") {
        emailDeliveryMessage = `Confirmation email sent to ${trip.participants.join(", ")}.`;
        renderDashboardIfSelected(trip);
        showToast(`Confirmation email sent via ${kind}.`);
        return;
      }
      if (result.status === "previewed") {
        showEmailDeliveryFallback(
          trip,
          "Email delivery is in demo/unconfigured mode; a preview was saved on the configured backend. No email was sent."
        );
        return;
      }
    } catch (error) {
      console.warn(`${kind} confirmation delivery unavailable`, error);
    } finally {
      clearTimeout(timeout);
    }
  }
  showEmailDeliveryFallback(
    trip,
    "No confirmation backend is configured or reachable. No email was sent; open an email draft or download the calendar fallback."
  );
}

root.addEventListener("submit", async (event) => {
  const form = event.target;
  if (form.matches("[data-trip-lookup]")) {
    event.preventDefault();
    const email = normalized(new FormData(form).get("email"));
    const matches = allTrips.filter((trip) => trip.participants.some((participant) => normalized(participant) === email));
    root.querySelector("[data-lookup-status]").textContent = matches.length ? `${matches.length} trip${matches.length === 1 ? "" : "s"} found.` : "No trips found for this email address.";
    root.querySelector("[data-lookup-results]").innerHTML = matches.map((trip) => `<article class="lookup-result"><h3>${escapeHtml(trip.title)}</h3><p>${escapeHtml(trip.countries.join(" · "))} — ${escapeHtml(trip.destination)}</p><p>${escapeHtml(trip.start_date)} – ${escapeHtml(trip.end_date)}</p><a href="${escapeHtml(tripUrl(tripId(trip)))}">Open trip dashboard ↗</a></article>`).join("");
    return;
  }
  const trip = selectedTrip();
  if (!trip) return;
  if (form.matches("[data-edit-trip-destinations]")) {
    event.preventDefault();
    const values = new FormData(form);
    if (values.get("end_date") < values.get("start_date")) return showToast("End date must be on or after the start date.");
    if ((new Date(values.get("end_date")) - new Date(values.get("start_date"))) / 86400000 > 365) return showToast("Trip dates must cover 1 to 366 days.");
    const state = destinationStates.get(form);
    if (!state?.selectedCountries.length || !state?.selectedCities.length) return showToast("Select at least one country and city.");
    trip.countries = state.selectedCountries.map((country) => country.name);
    trip.cities = structuredClone(state.selectedCities);
    trip.currency = normalizeCurrency(values.get("currency"), state.selectedCountries[0].currency);
    trip.currency_customized = state.currencyManual;
    trip.destination = trip.cities.map((city) => city.name).join(" · ");
    trip.start_date = String(values.get("start_date"));
    trip.end_date = String(values.get("end_date"));
    trip.timezones = destinationTimezones(state);
    trip.timezone = trip.timezones[0] || "Etc/UTC";
    const oldDays = new Map(trip.days.map((day) => [day.date, day]));
    trip.days = makeDays(trip.start_date, trip.end_date).map((day) => {
      const next = oldDays.get(day.date) || {
        ...day, cities: [trip.cities[0]].filter(Boolean),
        city: trip.cities[0]?.name || "", country: trip.cities[0]?.country || "",
      };
      next.cities = (next.cities || []).map((city) => {
        const exact = trip.cities.find((candidate) => cityIdentity(candidate) === cityIdentity(city));
        if (exact) return exact;
        const named = trip.cities.filter((candidate) => normalized(candidate.name) === normalized(city.name));
        if (named.length === 1) return named[0];
        return named.find((candidate) => normalized(candidate.country) === normalized(city.country)) || null;
      }).filter(Boolean);
      next.city = next.cities[0]?.name || "";
      if (!trip.countries.includes(next.country)) next.country = next.cities[0]?.country || "";
      next.activities?.forEach((activity) => {
        if (activity.city_tag && !next.cities.some((city) => city.name === activity.city_tag)) activity.city_tag = "";
      });
      return next;
    });
    await saveTrip(trip);
  } else if (form.matches("[data-day-form]")) {
    event.preventDefault();
    const day = trip.days.find((item) => item.id === form.dataset.dayId);
    const values = new FormData(form);
    const names = values.getAll("cities");
    day.cities = trip.cities.filter((city) => names.includes(city.name));
    if (!day.cities.length) return showToast("Select at least one city for this day.");
    day.city = day.cities[0].name;
    day.country = String(values.get("country") || day.cities[0].country || "");
    day.name = day.theme = String(values.get("theme") || "").trim();
    day.activities.forEach((activity) => {
      if (activity.city_tag && !day.cities.some((city) => city.name === activity.city_tag)) activity.city_tag = "";
    });
    await saveTrip(trip);
  } else if (form.matches("[data-activity-form]")) {
    event.preventDefault();
    const day = trip.days.find((item) => item.id === form.dataset.dayId);
    const values = new FormData(form);
    const existing = day.activities.find((item) => item.id === form.dataset.activityId);
    const item = existing || { id: id() };
    Object.assign(item, {
      title: String(values.get("title")).trim(), item_type: String(values.get("item_type")),
      category: String(values.get("category")), time: String(values.get("time") || ""),
      is_timed: Boolean(values.get("time")), city_tag: String(values.get("city_tag") || ""),
      location: String(values.get("location") || "").trim(), address: String(values.get("address") || "").trim(),
      lat: String(values.get("lat") || "").trim() || null, lon: String(values.get("lon") || "").trim() || null,
      phone: String(values.get("phone") || "").trim(), website: normalizeWebsite(values.get("website")),
      confirmation_code: String(values.get("confirmation_code") || "").trim(), notes: String(values.get("notes") || "").trim(),
      check_in_date: String(values.get("check_in_date") || ""), check_out_date: String(values.get("check_out_date") || ""),
      projected_amount: Number(values.get("projected_amount") || 0).toFixed(2), projected_currency: normalizeCurrency(values.get("projected_currency"), trip.currency),
      sort_order: existing?.sort_order || day.activities.length + 1, enrichment_source: "", enrichment_confidence: "unverified",
    });
    if (item.check_in_date && item.check_out_date && item.check_out_date < item.check_in_date) return showToast("Check-out must be on or after check-in.");
    if (!existing) day.activities.push(item);
    await saveTrip(trip);
  } else if (form.matches("[data-expense-form]")) {
    event.preventDefault();
    const values = new FormData(form);
    const existing = trip.expenses.find((item) => item.id === form.dataset.expenseId);
    const expense = existing || { id: id() };
    Object.assign(expense, {
      title: String(values.get("title")).trim(), day_date: String(values.get("day_date")),
      amount: Number(values.get("amount")).toFixed(2), currency: normalizeCurrency(values.get("currency"), trip.currency),
      category: String(values.get("category")), paid_by: String(values.get("paid_by") || "").trim(),
    });
    if (expense.day_date < trip.start_date || expense.day_date > trip.end_date) return showToast("Expense date must be within the trip.");
    if (!existing) trip.expenses.push(expense);
    await saveTrip(trip);
  }
});

function normalizeWebsite(value) {
  const text = String(value || "").trim();
  if (!text || /^https?:\/\/$/i.test(text)) return "";
  return /^https?:\/\//i.test(text) ? text : `https://${text}`;
}

function wirePlaceAutocompletes() {
  const trip = selectedTrip();
  if (!trip) return;
  root.querySelectorAll(".place-autocomplete").forEach((picker) => {
    const input = picker.querySelector('[name="location"]');
    const results = picker.querySelector("[data-place-results]");
    const status = picker.querySelector(".place-status");
    const gpsButton = picker.querySelector("[data-use-current-location]");
    const lat = picker.querySelector('[name="lat"]');
    const lon = picker.querySelector('[name="lon"]');
    const form = picker.closest("form");
    const day = trip.days.find((item) => item.id === form?.dataset.dayId);
    let timer;
    let controller;
    let sequence = 0;
    const gpsChoice = { gps: true };

    function close() {
      results.hidden = true;
      input.setAttribute("aria-expanded", "false");
    }

    function choose(place) {
      if (place?.gps) {
        useCurrentLocation();
        return;
      }
      input.value = String(place.name || place.display_name || "").split(",")[0].trim();
      const address = form.querySelector('[name="address"]');
      if (address) address.value = place.display_name || input.value;
      if (lat) lat.value = place.lat || "";
      if (lon) lon.value = place.lon || "";
      status.textContent = "Place selected from OpenStreetMap. You can still edit every field.";
      close();
    }

    function pinnedLabel(latitude, longitude) {
      return `Pinned Location (${Number(latitude).toFixed(4)}, ${Number(longitude).toFixed(4)})`;
    }

    function renderMatches(matches = []) {
      results.replaceChildren();
      const choices = [gpsChoice, ...matches];
      choices.forEach((place) => {
        const option = document.createElement("li");
        option.setAttribute("role", "option");
        if (place.gps) {
          option.className = "gps-option";
          option.textContent = "📍 Use my current location";
        } else {
          option.textContent = place.display_name;
        }
        option.addEventListener("pointerdown", (event) => event.preventDefault());
        option.addEventListener("click", () => choose(place));
        results.append(option);
      });
      results.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }

    function applyPin(latitude, longitude, place = {}) {
      const details = place.address || {};
      const namedetails = place.namedetails || {};
      const resolvedName = place.name || place.place_name || namedetails.name
        || details.amenity || details.tourism || details.building || details.road
        || String(place.display_name || "").split(",")[0];
      input.value = resolvedName || pinnedLabel(latitude, longitude);
      const address = form.querySelector('[name="address"]');
      if (address) address.value = place.display_name || (
        typeof place.address === "string" ? place.address : ""
      );
      if (lat) lat.value = String(latitude);
      if (lon) lon.value = String(longitude);
      close();
    }

    function locationError(error) {
      if (error?.code === 1) {
        status.textContent = "Location access denied — you can type a place name manually.";
      } else if (error?.code === 3) {
        status.textContent = "Location request timed out — you can type a place name manually.";
      } else {
        status.textContent = "Location is unavailable — you can type a place name manually.";
      }
    }

    function useCurrentLocation() {
      if (!("geolocation" in navigator)) {
        locationError({ code: 2 });
        return;
      }
      status.textContent = "Locating...";
      gpsButton.disabled = true;
      navigator.geolocation.getCurrentPosition(async (position) => {
        const latitude = position.coords.latitude;
        const longitude = position.coords.longitude;
        if (!navigator.onLine) {
          applyPin(latitude, longitude);
          status.textContent = "Pinned current coordinates offline. You can add details manually.";
          gpsButton.disabled = false;
          return;
        }
        status.textContent = "Locating... Finding the address...";
        const params = new URLSearchParams({
          format: "jsonv2", lat: String(latitude), lon: String(longitude),
          addressdetails: "1", namedetails: "1", "accept-language": "en",
        });
        try {
          const response = await fetch(`https://nominatim.openstreetmap.org/reverse?${params}`, {
            headers: { Accept: "application/json" },
          });
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          const place = await response.json();
          applyPin(latitude, longitude, place);
          status.textContent = "Current location added. You can still edit the name and address.";
        } catch (error) {
          applyPin(latitude, longitude);
          status.textContent = "Location pinned; address lookup was unavailable. You can type it manually.";
          console.warn("Reverse geocoding unavailable", error);
        } finally {
          gpsButton.disabled = false;
        }
      }, (error) => {
        locationError(error);
        gpsButton.disabled = false;
      }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 60000 });
    }

    async function search() {
      clearTimeout(timer);
      controller?.abort();
      close();
      renderMatches();
      const query = input.value.trim();
      if (query.length < 2) {
        status.textContent = "Choose your current location or type a venue, branch, or stop.";
        return;
      }
      if (!navigator.onLine) {
        status.textContent = "Offline — keep the typed place and address.";
        return;
      }
      const requestId = ++sequence;
      timer = setTimeout(async () => {
        controller = new AbortController();
        status.textContent = "Searching nearby places…";
        const selectedCities = day?.cities?.length ? day.cities : trip.cities;
        const countryCodes = [...new Set(selectedCities.map((city) => city.country_code).filter(Boolean))];
        const cityBias = selectedCities.map((city) => city.name).filter(Boolean).join(", ");
        const countryBias = [...new Set(selectedCities.map((city) => city.country).filter(Boolean))].join(", ");
        const params = new URLSearchParams({
          q: [query, cityBias, countryBias].filter(Boolean).join(", "),
          format: "jsonv2", addressdetails: "1", limit: "8", "accept-language": "en",
        });
        if (countryCodes.length) params.set("countrycodes", countryCodes.join(",").toLowerCase());
        try {
          const response = await fetch(`https://nominatim.openstreetmap.org/search?${params}`, {
            signal: controller.signal, headers: { Accept: "application/json" },
          });
          if (!response.ok) throw new Error(`HTTP ${response.status}`);
          const matches = await response.json();
          if (requestId !== sequence) return;
          renderMatches(matches);
          status.textContent = matches.length
            ? "Select a result from © OpenStreetMap contributors, or keep the typed place."
            : "No place match — your typed place and address will still be saved.";
        } catch (error) {
          if (error.name !== "AbortError" && requestId === sequence) {
            status.textContent = "Place search unavailable — keep the typed place and address.";
          }
        }
      }, 350);
    }
    input.addEventListener("input", () => {
      if (lat) lat.value = "";
      if (lon) lon.value = "";
      search();
    });
    input.addEventListener("focus", search);
    gpsButton.addEventListener("click", useCurrentLocation);
    input.addEventListener("blur", () => setTimeout(close, 100));
  });
}

root.addEventListener("click", async (event) => {
  if (event.target.closest("[data-load-sample]")) {
    const tripRef = push(ref(database, "trips"));
    let sample;
    try {
      const response = await fetch("./sample_data/sample_trip.json", { cache: "no-cache" });
      if (!response.ok) throw new Error(`Sample HTTP ${response.status}`);
      sample = await response.json();
    } catch (error) {
      showToast("The sample itinerary is unavailable. Reconnect and try again.");
      console.error("Could not load sample itinerary", error);
      return;
    }
    const trip = normalizeTrip({
      ...sample,
      id: tripRef.key,
      cloud_id: tripRef.key,
      source: "github-pages",
      updatedAt: new Date().toISOString(),
    });
    await saveTrip(trip, true);
    selectedTripId = tripId(trip);
    history.pushState(null, "", tripUrl(selectedTripId));
    renderDashboard(trip);
    return;
  }
  const trip = selectedTrip();
  if (!trip) return;
  if (event.target.closest("[data-export-calendar]")) exportCalendar(trip);
  if (event.target.closest("[data-refresh-weather]")) await refreshWeather(trip);
  if (event.target.closest("[data-delete-trip]")) {
    if (!confirm(`Delete "${trip.title}" and all of its cloud data?`)) return;
    allTrips = allTrips.filter((item) => tripId(item) !== tripId(trip));
    writeJson(CACHE_KEY, allTrips);
    if (navigator.onLine) await remove(ref(database, `trips/${tripId(trip)}`));
    else {
      queueTrip({ ...trip, deleted: true });
      showToast("Deletion is queued for Live Sync.");
    }
    selectedTripId = null;
    history.pushState(null, "", "./");
    renderHome();
  }
  const deleteItem = event.target.closest("[data-delete-item]");
  if (deleteItem) {
    if (!confirm("Delete this itinerary item?")) return;
    trip.days.forEach((day) => { day.activities = day.activities.filter((item) => item.id !== deleteItem.dataset.deleteItem); });
    await saveTrip(trip);
  }
  const deleteExpense = event.target.closest("[data-delete-expense]");
  if (deleteExpense) {
    if (!confirm("Delete this expense?")) return;
    trip.expenses = trip.expenses.filter((item) => item.id !== deleteExpense.dataset.deleteExpense);
    await saveTrip(trip);
  }
  const move = event.target.closest("[data-move-item]");
  if (move) {
    const day = trip.days.find((item) => item.activities.some((activity) => activity.id === move.dataset.moveItem));
    const index = day.activities.findIndex((item) => item.id === move.dataset.moveItem);
    const target = index + Number(move.dataset.direction);
    if (target >= 0 && target < day.activities.length) [day.activities[index], day.activities[target]] = [day.activities[target], day.activities[index]];
    day.activities.forEach((item, position) => { item.sort_order = position + 1; });
    await saveTrip(trip);
  }
  if (event.target.closest("[data-edit-trip]")) {
    const title = prompt("Trip name", trip.title);
    if (!title?.trim()) return;
    const emails = prompt("Participant emails, separated by commas", trip.participants.join(", "));
    const participants = parseEmails(emails);
    if (!participants.length || participants.some((email) => !validEmail(email))) return showToast("Enter valid participant emails.");
    trip.title = title.trim();
    trip.participants = participants;
    await saveTrip(trip);
  }
});

function renderCurrent() {
  const trip = selectedTrip();
  if (trip) renderDashboard(trip);
  else {
    selectedTripId = null;
    renderHome();
  }
}

window.addEventListener("popstate", () => {
  selectedTripId = new URL(location.href).searchParams.get("trip");
  renderCurrent();
});
window.addEventListener("online", async () => {
  setConnectivity();
  await flushPending();
});
window.addEventListener("offline", setConnectivity);
toast.querySelector("button").addEventListener("click", () => { toast.hidden = true; });

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("./service-worker.js").then(() => navigator.serviceWorker.ready)
    .then((registration) => registration.active?.postMessage({ type: "PRIME_OFFLINE_PAGES" }))
    .catch((error) => console.error("Offline support could not be initialized", error));
}

async function start() {
  root.setAttribute("aria-busy", "true");
  await loadCountries();
  renderCurrent();
  setConnectivity();
  onValue(ref(database, "trips"), (snapshot) => {
    const pending = pendingTrips();
    const remote = Object.entries(snapshot.val() || {}).map(([key, value]) => normalizeTrip({ ...value, id: key, cloud_id: key }));
    allTrips = remote.map((trip) => pending[tripId(trip)] || trip).concat(
      Object.values(pending).filter((trip) => !remote.some((remoteTrip) => tripId(remoteTrip) === tripId(trip)) && !trip.deleted)
    );
    writeJson(CACHE_KEY, allTrips);
    firebaseReady = true;
    renderCurrent();
    updateSyncStatus();
  }, (error) => {
    firebaseReady = false;
    setStaticStatus("Firebase unavailable; using the latest local cache.");
    updateSyncStatus();
    console.warn("Firebase subscription failed", error);
  });
  if (navigator.onLine) await flushPending();
  root.setAttribute("aria-busy", "false");
}

start();
