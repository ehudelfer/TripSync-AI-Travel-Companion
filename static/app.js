const offlineNotice = document.getElementById("offline-notice");
const offlineSnapshot = document.body.dataset.offlineSnapshot === "true";
const CLOUD_CACHE_KEY = "tripsync-cloud-snapshots-v1";
const LOCAL_MUTATION_KEY = "tripsync-offline-mutations-v1";
const PUBLIC_APP_URL = "https://ehudelfer.github.io/TripSync-AI-Travel-Companion/";
let cloudStore;

async function loadFirebase() {
  if (!cloudStore) {
    cloudStore = Promise.all([
      import("https://www.gstatic.com/firebasejs/10.14.1/firebase-app.js"),
      import("https://www.gstatic.com/firebasejs/10.14.1/firebase-database.js"),
      import("./firebase-config.js"),
    ]).then(([appModule, databaseModule, configModule]) => {
      const app = appModule.getApps().length
        ? appModule.getApp()
        : appModule.initializeApp(configModule.firebaseConfig);
      return {
        database: databaseModule.getDatabase(app),
        ...databaseModule,
      };
    });
  }
  return cloudStore;
}

const { normalizeEmail, validEmail } = TripSyncHelpers;

function cacheCloudTrips(trips) {
  try {
    localStorage.setItem(CLOUD_CACHE_KEY, JSON.stringify(trips));
  } catch (error) {
    console.warn("Could not cache cloud trip snapshots", error);
  }
}

function readCachedCloudTrips() {
  try {
    const saved = JSON.parse(localStorage.getItem(CLOUD_CACHE_KEY) || "[]");
    return Array.isArray(saved) ? saved : [];
  } catch (error) {
    console.warn("Could not read cached cloud trip snapshots", error);
    return [];
  }
}

function cloudTripsFromSnapshot(snapshot) {
  const value = snapshot.val();
  if (!value || typeof value !== "object") return [];
  return Object.entries(value).map(([id, trip]) => ({ ...trip, cloud_id: id }))
    .filter((trip) => trip && trip.title)
    .sort((left, right) => String(right.updatedAt || "").localeCompare(
      String(left.updatedAt || "")
    ));
}

function participantEmails(trip) {
  const participants = Array.isArray(trip.participants) ? trip.participants : [];
  return participants.map(normalizeEmail).filter(Boolean);
}

function cityNames(trip) {
  const cities = Array.isArray(trip.cities) ? trip.cities : [];
  return cities.map((city) => (
    typeof city === "string" ? city : city?.label || city?.name
  )).filter(Boolean);
}

function cloudTripUrl(trip, staticMode = false) {
  if (!staticMode && Number.isInteger(Number(trip.id)) && trip.source === "local") {
    return `/trips/${trip.id}`;
  }
  if (staticMode) {
    const url = new URL(window.location.href);
    url.search = new URLSearchParams({ trip: String(trip.cloud_id || trip.id) });
    return url.toString();
  }
  return `${PUBLIC_APP_URL}?${new URLSearchParams({ trip: String(trip.cloud_id || trip.id) })}`;
}

const dailyRouteMaps = new Map();

function initializeDailyRouteMaps() {
  document.querySelectorAll("[data-daily-route]").forEach((container) => {
    if (dailyRouteMaps.has(container)) return;
    let route;
    try {
      route = JSON.parse(container.dataset.route || "{}");
    } catch (error) {
      console.warn("Could not read daily route data", error);
      return;
    }
    const mapElement = container.querySelector("[data-route-map]");
    const status = container.querySelector("[data-route-status]");
    if (!mapElement || !route.stops?.length) return;
    if (!window.L) {
      if (status) status.textContent = "Map unavailable. The ordered route remains available above.";
      return;
    }
    const map = window.L.map(mapElement, { scrollWheelZoom: false });
    const points = route.stops.map((stop) => [stop.lat, stop.lon]);
    const tiles = window.L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19,
      attribution: 'Tiles &copy; <a href="https://www.esri.com/">Esri</a> &mdash; Esri, HERE, Garmin, USGS, NGA, EPA, NPS',
    });
    let tileFailed = false;
    tiles.on("tileerror", () => {
      tileFailed = true;
      if (status) status.textContent = "Map tiles are unavailable. Follow the ordered route above or open Google Maps.";
    });
    tiles.addTo(map);
    route.stops.forEach((stop, index) => {
      const marker = window.L.marker([stop.lat, stop.lon], {
        icon: window.L.divIcon({
          className: "route-marker",
          html: `<span>${index + 1}</span>`,
          iconSize: [30, 30],
          iconAnchor: [15, 30],
        }),
      }).addTo(map);
      const popup = document.createElement("div");
      popup.className = "route-popup";
      const heading = document.createElement("strong");
      heading.textContent = `${index + 1}. ${stop.time} · ${stop.title}`;
      const place = document.createElement("p");
      place.textContent = stop.address || stop.location || "Pinned location";
      const links = document.createElement("p");
      [["Google Maps ↗", stop.google_url], ["Waze ↗", stop.waze_url]].forEach(([label, href]) => {
        const link = document.createElement("a");
        link.href = href;
        link.target = "_blank";
        link.rel = "noopener noreferrer";
        link.textContent = label;
        links.append(link);
      });
      popup.append(heading, place, links);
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
    dailyRouteMaps.set(container, { map, status, tileFailed: () => tileFailed });
  });
}

window.addEventListener("load", initializeDailyRouteMaps);
let routeResizeFrame;
window.addEventListener("resize", () => {
  cancelAnimationFrame(routeResizeFrame);
  routeResizeFrame = requestAnimationFrame(() => {
    dailyRouteMaps.forEach(({ map }) => map.invalidateSize());
  });
});

document.addEventListener("toggle", (event) => {
  if (!event.target.open) return;
  requestAnimationFrame(() => {
    initializeDailyRouteMaps();
    event.target.closest(".day-card")?.querySelectorAll("[data-daily-route]").forEach((container) => {
      dailyRouteMaps.get(container)?.map.invalidateSize();
    });
  });
}, true);

function appendCloudTripCard(container, trip, staticMode = false) {
  const card = document.createElement("a");
  card.className = "trip-link cloud-trip-link";
  card.href = cloudTripUrl(trip, staticMode);
  const details = document.createElement("span");
  const title = document.createElement("strong");
  title.textContent = trip.title;
  const meta = document.createElement("small");
  const places = [trip.destination || "", ...cityNames(trip)].filter(Boolean);
  meta.textContent = `${places[0] || "Trip"} · ${trip.start_date || ""} – ${trip.end_date || ""}`;
  details.append(title, meta);
  const arrow = document.createElement("span");
  arrow.setAttribute("aria-hidden", "true");
  arrow.textContent = "☁ ↗";
  card.append(details, arrow);
  container.append(card);
}

async function publishLocalTripToCloud() {
  const tripId = document.body.dataset.localTripId;
  if (!tripId) return;
  const status = document.querySelector("[data-agent-status]");
  try {
    const response = await fetch(`/api/trips/${encodeURIComponent(tripId)}/itinerary`, {
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const trip = await response.json();
    const firebase = await loadFirebase();
    await firebase.set(firebase.ref(firebase.database, `trips/${tripId}`), {
      ...trip,
      source: "local",
      cloud_id: tripId,
      dashboard_url: `${window.location.origin}/trips/${tripId}`,
      updatedAt: new Date().toISOString(),
    });
    if (status) status.dataset.cloudStatus = "synced";
  } catch (error) {
    console.warn("Trip cloud synchronization unavailable", error);
  }
}

async function connectCloudTripList() {
  const container = document.querySelector("[data-cloud-trip-list]");
  const status = document.querySelector("[data-cloud-sync-status]");
  if (!container && !status) return;
  const cached = readCachedCloudTrips();
  if (cached.length && container) {
    container.replaceChildren();
    cached.forEach((trip) => appendCloudTripCard(container, trip));
  }
  try {
    const firebase = await loadFirebase();
    firebase.onValue(firebase.ref(firebase.database, "trips"), (snapshot) => {
      const trips = cloudTripsFromSnapshot(snapshot);
      cacheCloudTrips(trips);
      if (container) {
        container.replaceChildren();
        trips.forEach((trip) => appendCloudTripCard(container, trip));
      }
      if (status) {
        status.textContent = trips.length
          ? `${trips.length} cloud trip${trips.length === 1 ? "" : "s"} available.`
          : "Cloud sync is ready. New trips will be available on other devices.";
      }
    }, (error) => {
      if (status) status.textContent = "Cloud sync is unavailable; local trips still work.";
      console.warn("Firebase trip subscription failed", error);
    });
  } catch (error) {
    if (status) status.textContent = "Cloud sync is unavailable; local trips still work.";
    console.warn("Firebase could not initialize", error);
  }
}

async function searchCloudTrips(email) {
  const normalized = normalizeEmail(email);
  try {
    const firebase = await loadFirebase();
    const snapshot = await firebase.get(firebase.ref(firebase.database, "trips"));
    return cloudTripsFromSnapshot(snapshot).filter(
      (trip) => participantEmails(trip).includes(normalized)
    );
  } catch (error) {
    console.warn("Cloud trip lookup unavailable", error);
    return readCachedCloudTrips().filter(
      (trip) => participantEmails(trip).includes(normalized)
    );
  }
}

function updateOfflineState() {
  const offline = offlineSnapshot || !navigator.onLine;
  const syncIndicator = document.querySelector("[data-live-sync-status]");
  if (syncIndicator) {
    syncIndicator.textContent = offline ? "Offline Mode" : "Live Sync";
    syncIndicator.className = `sync-pill ${offline ? "offline" : "live"}`;
  }
  if (offlineNotice) {
    offlineNotice.hidden = !offline;
    offlineNotice.textContent = offlineSnapshot
      ? "Offline Mode — viewing a saved copy that may be out of date. Changes are queued until reconnect."
      : "Offline Mode — changes will be queued until you reconnect.";
  }
}

window.addEventListener("online", updateOfflineState);
window.addEventListener("offline", updateOfflineState);
updateOfflineState();
connectCloudTripList();
publishLocalTripToCloud();

const tripLookupForm = document.querySelector("[data-trip-lookup]");
if (tripLookupForm) {
  const status = document.getElementById("lookup-status");
  const results = document.querySelector("[data-trip-lookup-results]");
  const submit = tripLookupForm.querySelector('button[type="submit"]');
  tripLookupForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    status.textContent = "Looking for your trips...";
    status.classList.remove("error");
    results.replaceChildren();
    submit.disabled = true;
    try {
      const responsePromise = fetch(tripLookupForm.action, {
        method: "POST",
        body: new FormData(tripLookupForm),
        headers: { Accept: "application/json" },
      });
      const cloudPromise = searchCloudTrips(tripLookupForm.elements.email.value);
      const response = await responsePromise;
      const payload = await response.json();
      if (!response.ok) {
        const error = payload.errors?.find((item) => item.field === "email");
        throw new Error(error?.message || payload.detail || "Could not find trips. Try again.");
      }
      const cloudTrips = await cloudPromise;
      const combined = [...payload.trips];
      cloudTrips.forEach((trip) => {
        if (!combined.some((item) => String(item.id) === String(trip.id))) {
          combined.push({
            ...trip,
            url: cloudTripUrl(trip),
          });
        }
      });
      if (!combined.length) {
        status.textContent = "No trips found for this email address.";
        return;
      }
      status.textContent = `${combined.length} trip${combined.length === 1 ? "" : "s"} found.`;
      combined.forEach((trip) => {
        const card = document.createElement("article");
        card.className = "lookup-result";
        const heading = document.createElement("h3");
        heading.textContent = trip.title;
        card.append(heading);
        const places = document.createElement("p");
        const cities = cityNames(trip);
        const countries = Array.isArray(trip.countries) ? trip.countries : [];
        places.textContent = cities.length
          ? `${countries.join(" · ")} — ${cities.join(" · ")}`
          : trip.destination;
        card.append(places);
        const dates = document.createElement("p");
        dates.textContent = `${trip.start_date} – ${trip.end_date}`;
        card.append(dates);
        const link = document.createElement("a");
        link.href = trip.url;
        link.textContent = "Open trip dashboard ↗";
        card.append(link);
        results.append(card);
      });
    } catch (error) {
      status.textContent = error.message || "Trip lookup is unavailable. Try again.";
      status.classList.add("error");
    } finally {
      submit.disabled = false;
    }
  });
}

function setStaticStatus(message, isError = false) {
  const status = document.querySelector("[data-static-status]");
  if (!status) return;
  status.textContent = message;
  status.classList.toggle("error", isError);
}

function renderStaticTripDetails(trip) {
  const panel = document.querySelector("[data-static-trip-details]");
  if (!panel) return;
  panel.replaceChildren();
  if (!trip) {
    panel.hidden = true;
    return;
  }
  panel.hidden = false;
  const heading = document.createElement("h2");
  heading.textContent = trip.title;
  panel.append(heading);
  const summary = document.createElement("p");
  summary.className = "muted";
  summary.textContent = `${trip.destination || cityNames(trip).join(" · ")} · ${trip.start_date || ""} – ${trip.end_date || ""}`;
  panel.append(summary);
  const zones = document.createElement("p");
  zones.textContent = `Time zones: ${(Array.isArray(trip.timezones) ? trip.timezones : [trip.timezone]).filter(Boolean).join(", ")}`;
  panel.append(zones);
  const participants = document.createElement("p");
  participants.textContent = `Participants: ${(Array.isArray(trip.participants) ? trip.participants : []).join(", ") || "None"}`;
  panel.append(participants);
  const days = Array.isArray(trip.days) ? trip.days : [];
  days.forEach((day) => {
    const dayCard = document.createElement("article");
    dayCard.className = "lookup-result";
    const title = document.createElement("h3");
    title.textContent = `${day.date || ""}${day.name || day.theme ? ` · ${day.name || day.theme}` : ""}`;
    dayCard.append(title);
    const activities = Array.isArray(day.activities) ? day.activities : [];
    activities.forEach((activity) => {
      const item = document.createElement("p");
      item.textContent = `${activity.time || "Any time"} · ${activity.title}`;
      dayCard.append(item);
    });
    if (!activities.length) {
      const empty = document.createElement("p");
      empty.textContent = "No itinerary items are included in this snapshot.";
      dayCard.append(empty);
    }
    panel.append(dayCard);
  });
  const actions = document.createElement("div");
  actions.className = "static-trip-actions";
  const rename = document.createElement("button");
  rename.type = "button";
  rename.className = "secondary";
  rename.textContent = "Rename trip";
  rename.dataset.staticRename = "";
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "danger";
  remove.textContent = "Delete cloud trip";
  remove.dataset.staticDelete = "";
  actions.append(rename, remove);
  panel.append(actions);
}

async function initializeStaticCloudApp() {
  const appRoot = document.querySelector("[data-static-app]");
  if (!appRoot) return;
  const form = appRoot.querySelector("[data-static-trip-form]");
  const list = appRoot.querySelector("[data-static-trip-list]");
  const lookup = appRoot.querySelector("[data-static-lookup]");
  const details = appRoot.querySelector("[data-static-trip-details]");
  let allTrips = readCachedCloudTrips();
  let selectedId = new URL(window.location.href).searchParams.get("trip");

  function render() {
    list.replaceChildren();
    allTrips.forEach((trip) => appendCloudTripCard(list, trip, true));
    renderStaticTripDetails(
      allTrips.find((trip) => String(trip.cloud_id || trip.id) === String(selectedId))
    );
  }

  render();
  setStaticStatus(
    offlineSnapshot || !navigator.onLine
      ? "Offline: showing saved cloud snapshots."
      : "Connecting to Firebase..."
  );
  try {
    const firebase = await loadFirebase();
    firebase.onValue(firebase.ref(firebase.database, "trips"), (snapshot) => {
      allTrips = cloudTripsFromSnapshot(snapshot);
      cacheCloudTrips(allTrips);
      setStaticStatus(`${allTrips.length} shared trip${allTrips.length === 1 ? "" : "s"} loaded from Firebase.`);
      render();
    }, (error) => {
      setStaticStatus("Cloud sync is unavailable. Showing the last saved snapshots.", true);
      console.warn("Firebase trip subscription failed", error);
    });

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const values = new FormData(form);
      if (new Date(String(values.get("end_date"))) < new Date(String(values.get("start_date")))) {
        setStaticStatus("End date must be on or after the start date.", true);
        return;
      }
      const participants = TripSyncHelpers.parseEmails(values.get("participants"));
      if (!participants.length || participants.some((email) => !validEmail(email))) {
        setStaticStatus("Enter one or more valid participant email addresses.", true);
        return;
      }
      const countries = String(values.get("countries") || "").split(",")
        .map((country) => country.trim()).filter(Boolean);
      const cities = String(values.get("cities") || "").split(",")
        .map((city) => city.trim()).filter(Boolean)
        .map((name) => ({ name, label: name, country: countries[0] || "" }));
      const tripRef = firebase.push(firebase.ref(firebase.database, "trips"));
      const startDate = String(values.get("start_date"));
      const endDate = String(values.get("end_date"));
      const dayCount = Math.max(
        1,
        Math.round((new Date(endDate) - new Date(startDate)) / 86400000) + 1,
      );
      const timezone = Intl.DateTimeFormat().resolvedOptions().timeZone || "Etc/UTC";
      try {
        await firebase.set(tripRef, {
          id: tripRef.key,
          cloud_id: tripRef.key,
          title: String(values.get("title") || "").trim(),
          destination: cities.map((city) => city.name).join(" · "),
          countries,
          cities,
          start_date: startDate,
          end_date: endDate,
          timezone,
          timezones: [timezone],
          participants,
          days: Array.from({ length: Math.min(dayCount, 366) }, (_, index) => {
            const date = new Date(`${startDate}T00:00:00`);
            date.setDate(date.getDate() + index);
            return {
              date: date.toISOString().slice(0, 10),
              cities: cities.length ? [cities[0]] : [],
              city: cities[0]?.name || "",
              country: countries[0] || "",
              name: "",
              activities: [],
            };
          }),
          source: "github-pages",
          updatedAt: new Date().toISOString(),
        });
        form.reset();
        setStaticStatus("Trip saved to Firebase and shared across your devices.");
      } catch (error) {
        setStaticStatus("The trip could not be saved to Firebase. Check the database rules and connection.", true);
        console.error("Cloud trip creation failed", error);
      }
    });

    lookup.addEventListener("submit", (event) => {
      event.preventDefault();
      const email = normalizeEmail(new FormData(lookup).get("email"));
      const matches = allTrips.filter(
        (trip) => participantEmails(trip).includes(email)
      );
      list.replaceChildren();
      matches.forEach((trip) => appendCloudTripCard(list, trip, true));
      setStaticStatus(matches.length
        ? `${matches.length} trip${matches.length === 1 ? "" : "s"} found for this email.`
        : "No trips found for this email address.");
    });

    details.addEventListener("click", async (event) => {
      const trip = allTrips.find(
        (item) => String(item.cloud_id || item.id) === String(selectedId)
      );
      if (!trip) return;
      const tripRef = firebase.ref(firebase.database, `trips/${trip.cloud_id || trip.id}`);
      if (event.target.closest("[data-static-rename]")) {
        const title = window.prompt("Trip name", trip.title);
        if (!title || !title.trim()) return;
        try {
          await firebase.update(tripRef, {
            title: title.trim(),
            updatedAt: new Date().toISOString(),
          });
        } catch (error) {
          setStaticStatus("The trip name could not be updated in Firebase.", true);
          console.error("Cloud trip update failed", error);
        }
      }
      if (event.target.closest("[data-static-delete]")) {
        if (!window.confirm(`Delete "${trip.title}" from the cloud?`)) return;
        try {
          await firebase.remove(tripRef);
          selectedId = null;
          history.replaceState(null, "", window.location.pathname);
          renderStaticTripDetails(null);
        } catch (error) {
          setStaticStatus("The cloud trip could not be deleted.", true);
          console.error("Cloud trip deletion failed", error);
        }
      }
    });
  } catch (error) {
    setStaticStatus("Firebase could not load. The last saved snapshots remain available.", true);
    console.warn("Static Firebase app could not initialize", error);
  }
}

initializeStaticCloudApp();

document.addEventListener("submit", (event) => {
  if (offlineSnapshot || !navigator.onLine) {
    const form = event.target;
    event.preventDefault();
    if (form.method?.toLowerCase() === "post") {
      try {
        const pending = JSON.parse(localStorage.getItem(LOCAL_MUTATION_KEY) || "[]");
        pending.push({
          action: form.action,
          method: form.method.toUpperCase(),
          entries: Array.from(new FormData(form).entries()),
        });
        localStorage.setItem(LOCAL_MUTATION_KEY, JSON.stringify(pending));
        showToast("Saved in Offline Mode. It will sync after reconnection.");
        form.reset();
      } catch (error) {
        showToast("This change could not be queued. Keep this page open and try again.");
        console.error("Offline mutation queue failed", error);
      }
    }
    updateOfflineState();
    return;
  }
  const message = event.target.dataset.confirm;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

async function flushLocalMutations() {
  if (!navigator.onLine || offlineSnapshot) return;
  let pending = [];
  try {
    pending = JSON.parse(localStorage.getItem(LOCAL_MUTATION_KEY) || "[]");
  } catch (error) {
    console.warn("Could not read offline mutations", error);
    return;
  }
  while (pending.length) {
    const mutation = pending[0];
    try {
      const response = await fetch(mutation.action, {
        method: mutation.method,
        body: new URLSearchParams(mutation.entries),
        headers: { Accept: "application/json" },
        redirect: "manual",
      });
      if (!response.ok && ![302, 303].includes(response.status)) throw new Error(
        `Offline mutation failed with HTTP ${response.status}`
      );
      pending.shift();
      localStorage.setItem(LOCAL_MUTATION_KEY, JSON.stringify(pending));
    } catch (error) {
      console.warn("Offline mutation sync paused", error);
      break;
    }
  }
  if (!pending.length && document.body.dataset.localTripId) publishLocalTripToCloud();
}

window.addEventListener("online", flushLocalMutations);
if (navigator.onLine) flushLocalMutations();

const dashboardToast = document.getElementById("dashboard-toast");
function showToast(message) {
  if (!dashboardToast) return;
  dashboardToast.querySelector("span").textContent = message;
  dashboardToast.hidden = false;
  dashboardToast.querySelector("button").focus();
}
if (dashboardToast) {
  dashboardToast.querySelector("button").addEventListener("click", () => {
    dashboardToast.hidden = true;
  });
}

if ("serviceWorker" in navigator) {
  const workerUrl = document.querySelector("[data-static-app]")
    ? "./service-worker.js"
    : "/service-worker.js";
  navigator.serviceWorker.register(workerUrl).then(() => navigator.serviceWorker.ready)
    .then((registration) => {
      if (registration.active) registration.active.postMessage({ type: "PRIME_OFFLINE_PAGES" });
    })
    .catch((error) => console.error("Offline support could not be initialized", error));
}

const agentStatus = document.querySelector("[data-agent-status]");
if (agentStatus && (offlineSnapshot || !navigator.onLine)) {
  agentStatus.textContent = "Agent status is unavailable offline.";
} else if (agentStatus && agentStatus.textContent.includes("Refreshing")) {
  const poll = window.setInterval(async () => {
    try {
      const response = await fetch(agentStatus.dataset.agentStatus);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (data.status !== "Refreshing") {
        window.clearInterval(poll);
        agentStatus.textContent = `Agent status: ${data.status} — reload the page to see results.`;
      }
    } catch (error) {
      window.clearInterval(poll);
      agentStatus.textContent = "Could not check agent status. Reload the page to try again.";
      console.error("Agent status check failed", error);
    }
  }, 2000);
}

function closeCombobox(input, results) {
  results.hidden = true;
  input.setAttribute("aria-expanded", "false");
  input.removeAttribute("aria-activedescendant");
}

function wireComboboxKeys(input, results, selectItem, state) {
  input.addEventListener("keydown", (event) => {
    const options = results.querySelectorAll('[role="option"]');
    if (event.key === "Escape") {
      closeCombobox(input, results);
      state.activeIndex = -1;
    } else if (
      !results.hidden && options.length
      && (event.key === "ArrowDown" || event.key === "ArrowUp")
    ) {
      event.preventDefault();
      if (state.activeIndex >= 0) {
        options[state.activeIndex].setAttribute("aria-selected", "false");
      }
      state.activeIndex = event.key === "ArrowDown"
        ? (state.activeIndex + 1) % options.length
        : (state.activeIndex <= 0 ? options.length - 1 : state.activeIndex - 1);
      options[state.activeIndex].setAttribute("aria-selected", "true");
      input.setAttribute("aria-activedescendant", options[state.activeIndex].id);
      options[state.activeIndex].scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter" && input.value.trim()) {
      event.preventDefault();
      if (!results.hidden && state.matches.length) {
        selectItem(state.matches[state.activeIndex < 0 ? 0 : state.activeIndex]);
      }
    }
  });
}

const countryPickers = [];
document.querySelectorAll("[data-country-picker]").forEach((picker) => {
  const input = picker.querySelector('input[type="text"]');
  const results = picker.querySelector('[role="listbox"]');
  const tags = picker.querySelector(".selection-tags");
  const values = picker.querySelector(".selection-values");
  const status = picker.querySelector('[role="status"]');
  const selected = new Map();
  const state = { matches: [], activeIndex: -1 };
  let timer;
  let controller;
  let sequence = 0;

  JSON.parse(picker.dataset.selected || "[]").forEach((name) => {
    selected.set(name, { name, code: "" });
  });

  function notify() {
    if (selected.size && Array.from(selected.values()).some((item) => !item.code)) return;
    document.dispatchEvent(new CustomEvent("countries-changed", {
      detail: Array.from(selected.values()),
    }));
  }

  function render() {
    tags.replaceChildren();
    values.replaceChildren();
    selected.forEach((item) => {
      const tag = document.createElement("span");
      tag.className = "selection-tag";
      tag.append(document.createTextNode(item.name));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", `Remove ${item.name}`);
      remove.addEventListener("click", () => {
        selected.delete(item.name);
        render();
        input.focus();
      });
      tag.append(remove);
      tags.append(tag);
      const hidden = document.createElement("input");
      hidden.type = "hidden";
      hidden.name = "countries";
      hidden.value = item.name;
      values.append(hidden);
    });
    const count = selected.size;
    input.setCustomValidity(count ? "" : "Select at least one country from the suggestions.");
    status.textContent = count
      ? `${count} countr${count === 1 ? "y" : "ies"} selected.`
      : "Select at least one country.";
    notify();
  }

  function selectCountry(item) {
    if (!selected.has(item.name)) selected.set(item.name, item);
    input.value = "";
    closeCombobox(input, results);
    render();
    input.focus();
  }

  async function search() {
    clearTimeout(timer);
    if (controller) controller.abort();
    const requestId = ++sequence;
    const query = input.value.trim();
    closeCombobox(input, results);
    results.replaceChildren();
    state.activeIndex = -1;
    if (!query) return render();
    timer = setTimeout(async () => {
      controller = new AbortController();
      status.textContent = "Searching countries...";
      try {
        const response = await fetch(`/api/countries?${new URLSearchParams({ q: query })}`, {
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const items = await response.json();
        if (requestId !== sequence) return;
        state.matches = items.filter((item) => !selected.has(item.name));
        state.matches.forEach((item, index) => {
          const option = document.createElement("li");
          option.id = `${results.id}-option-${index}`;
          option.setAttribute("role", "option");
          option.setAttribute("aria-selected", "false");
          option.textContent = item.name;
          option.addEventListener("pointerdown", (event) => event.preventDefault());
          option.addEventListener("click", () => selectCountry(item));
          results.append(option);
        });
        if (state.matches.length) {
          results.hidden = false;
          input.setAttribute("aria-expanded", "true");
          const count = state.matches.length;
          status.textContent = `${count} ${count === 1 ? "country" : "countries"} available. Use arrow keys or Enter.`;
        } else {
          status.textContent = "No matching countries available.";
        }
      } catch (error) {
        if (error.name !== "AbortError" && requestId === sequence) {
          status.textContent = "Country search is unavailable. Try again.";
        }
      }
    }, 200);
  }

  input.addEventListener("input", search);
  input.addEventListener("blur", () => closeCombobox(input, results));
  wireComboboxKeys(input, results, selectCountry, state);
  countryPickers.push({ picker, selected });
  render();
  Promise.all(Array.from(selected.values()).map(async (item) => {
    if (item.code) return;
    try {
      const response = await fetch(`/api/countries?${new URLSearchParams({ q: item.name })}`);
      if (!response.ok) return;
      const matches = await response.json();
      const match = matches.find((candidate) => candidate.name === item.name);
      if (match) selected.set(item.name, match);
    } catch (error) {
      console.warn("Could not hydrate saved country metadata", error);
    }
  })).then(render);
});

document.querySelectorAll("[data-city-picker]").forEach((picker) => {
  const input = picker.querySelector('input[type="text"]');
  const results = picker.querySelector('[role="listbox"]');
  const tags = picker.querySelector(".selection-tags");
  const values = picker.querySelector(".selection-values");
  const status = picker.querySelector('[role="status"]');
  const selected = new Map();
  const state = { matches: [], activeIndex: -1 };
  let countries = [];
  let timer;
  let controller;
  let sequence = 0;

  JSON.parse(picker.dataset.selected || "[]").forEach((item) => {
    const key = [item.name, item.region || "", item.country_code || ""].join("|").toLocaleLowerCase();
    selected.set(key, item);
  });

  function render() {
    tags.replaceChildren();
    values.replaceChildren();
    selected.forEach((item) => {
      const tag = document.createElement("span");
      tag.className = "selection-tag";
      tag.append(document.createTextNode(item.label));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", `Remove ${item.label}`);
      remove.addEventListener("click", () => {
        selected.delete(cityKey(item));
        render();
        input.focus();
      });
      tag.append(remove);
      tags.append(tag);
      const hidden = document.createElement("input");
      hidden.type = "hidden";
      hidden.name = "cities";
      hidden.value = JSON.stringify(item);
      values.append(hidden);
    });
    input.setCustomValidity(
      selected.size ? "" : "Select at least one city from the suggestions."
    );
    const count = selected.size;
    status.textContent = count
      ? `${count} ${count === 1 ? "city" : "cities"} selected.`
      : "Select countries, then search for one or more cities.";
  }

  function cityKey(item) {
    return [item.name, item.region || "", item.country_code || ""].join("|").toLocaleLowerCase();
  }

  function selectCity(item) {
    selected.set(cityKey(item), item);
    input.value = "";
    closeCombobox(input, results);
    render();
    input.focus();
  }

  async function search() {
    clearTimeout(timer);
    if (controller) controller.abort();
    const requestId = ++sequence;
    const query = input.value.trim();
    closeCombobox(input, results);
    results.replaceChildren();
    state.activeIndex = -1;
    if (!countries.length) {
      status.textContent = "Select at least one country before searching for cities.";
      return;
    }
    if (query.length < 2) {
      render();
      return;
    }
    timer = setTimeout(async () => {
      controller = new AbortController();
      status.textContent = "Searching cities...";
      const params = new URLSearchParams({ q: query });
      countries.forEach((country) => {
        if (country.code) params.append("country", country.code);
      });
      try {
        const response = await fetch(`/destinations?${params}`, { signal: controller.signal });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const items = await response.json();
        if (requestId !== sequence) return;
        state.matches = items.filter((item) => !selected.has(cityKey(item)));
        state.matches.forEach((item, index) => {
          const option = document.createElement("li");
          option.id = `${results.id}-option-${index}`;
          option.setAttribute("role", "option");
          option.setAttribute("aria-selected", "false");
          option.textContent = item.label;
          option.addEventListener("pointerdown", (event) => event.preventDefault());
          option.addEventListener("click", () => selectCity(item));
          results.append(option);
        });
        if (state.matches.length) {
          results.hidden = false;
          input.setAttribute("aria-expanded", "true");
          status.textContent = `${state.matches.length} city suggestions. Use arrow keys or Enter.`;
        } else {
          status.textContent = "No matching cities in the selected countries.";
        }
      } catch (error) {
        if (error.name !== "AbortError" && requestId === sequence) {
          status.textContent = "City search is unavailable. Try again when connected.";
        }
      }
    }, 300);
  }

  document.addEventListener("countries-changed", (event) => {
    countries = event.detail;
    const allowedCodes = new Set(countries.map((country) => country.code).filter(Boolean));
    let removed = 0;
    selected.forEach((city, key) => {
      if (city.country_code && allowedCodes.has(city.country_code)) return;
      selected.delete(key);
      removed++;
    });
    render();
    if (removed) {
      status.textContent = `Removed ${removed} city selection${removed === 1 ? "" : "s"} from countries no longer selected.`;
      closeCombobox(input, results);
      return;
    }
    search();
  });
  input.addEventListener("input", search);
  input.addEventListener("blur", () => closeCombobox(input, results));
  wireComboboxKeys(input, results, selectCity, state);
  render();
});

const timezoneSummary = document.querySelector("[data-timezone-summary]");
if (timezoneSummary) {
  let sequence = 0;
  let controller;
  document.addEventListener("countries-changed", async (event) => {
    const requestId = ++sequence;
    if (controller) controller.abort();
    const countries = event.detail.map((country) => country.name);
    if (!countries.length) {
      timezoneSummary.textContent = "Choose a country to derive the IANA time zone automatically.";
      return;
    }
    controller = new AbortController();
    const params = new URLSearchParams();
    countries.forEach((country) => params.append("countries", country));
    try {
      const response = await fetch(`/api/timezones?${params}`, { signal: controller.signal });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (requestId !== sequence) return;
      timezoneSummary.textContent = `${data.primary} (primary). Applicable zones: ${data.timezones.join(", ")}.`;
      const form = timezoneSummary.closest("form");
      const currency = form?.querySelector("[data-trip-currency]");
      const manual = form?.querySelector("[data-currency-manual]");
      if (currency && manual?.value !== "true") currency.value = data.currency;
    } catch (error) {
      if (error.name !== "AbortError" && requestId === sequence) {
        timezoneSummary.textContent = "Could not derive the time zones. Try again.";
      }
    }
  });
}

document.querySelectorAll("[data-day-city-picker]").forEach((picker) => {
  const input = picker.querySelector('input[type="text"]');
  const results = picker.querySelector('[role="listbox"]');
  const tags = picker.querySelector(".selection-tags");
  const values = picker.querySelector(".selection-values");
  const status = picker.querySelector('[role="status"]');
  const available = JSON.parse(picker.dataset.available || "[]");
  const selected = new Map();
  const state = { matches: [], activeIndex: -1 };
  JSON.parse(picker.dataset.selected || "[]").forEach((city) => {
    selected.set(city.name.toLocaleLowerCase(), city);
  });
  selected.forEach((city) => {
    if (!available.some((candidate) => candidate.name === city.name)) available.push(city);
  });

  function render() {
    tags.replaceChildren();
    values.replaceChildren();
    selected.forEach((city, key) => {
      const tag = document.createElement("span");
      tag.className = "selection-tag";
      tag.append(document.createTextNode(city.label || city.name));
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", `Remove ${city.label || city.name}`);
      remove.addEventListener("click", () => {
        selected.delete(key);
        render();
      });
      tag.append(remove);
      tags.append(tag);
      const hidden = document.createElement("input");
      hidden.type = "hidden";
      hidden.name = "cities";
      hidden.value = JSON.stringify(city);
      values.append(hidden);
    });
    status.textContent = selected.size
      ? `${selected.size} ${selected.size === 1 ? "city" : "cities"} selected.`
      : "Select at least one city for this day.";
    input.setCustomValidity(selected.size ? "" : "Select at least one city for this day.");
  }

  function selectCity(city) {
    selected.set(city.name.toLocaleLowerCase(), city);
    input.value = "";
    closeCombobox(input, results);
    render();
  }

  function search() {
    const query = input.value.trim().toLocaleLowerCase();
    results.replaceChildren();
    state.activeIndex = -1;
    state.matches = available.filter((city) => (
      !selected.has(city.name.toLocaleLowerCase())
      && city.name.toLocaleLowerCase().includes(query)
    ));
    if (!query) {
      closeCombobox(input, results);
      return;
    }
    state.matches.forEach((city, index) => {
      const option = document.createElement("li");
      option.id = `${results.id || input.id}-option-${index}`;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", "false");
      option.textContent = city.label || city.name;
      option.addEventListener("pointerdown", (event) => event.preventDefault());
      option.addEventListener("click", () => selectCity(city));
      results.append(option);
    });
    results.hidden = !state.matches.length;
    input.setAttribute("aria-expanded", String(Boolean(state.matches.length)));
    status.textContent = state.matches.length
      ? `${state.matches.length} matching trip cities.`
      : "No matching cities in this trip.";
  }

  input.addEventListener("input", search);
  input.addEventListener("blur", () => closeCombobox(input, results));
  wireComboboxKeys(input, results, selectCity, state);
  render();
});

document.querySelectorAll("[data-place-search]").forEach((input) => {
  const form = input.closest("form");
  const results = input.parentElement.querySelector(".place-results");
  const status = input.parentElement.querySelector(".place-status");
  const gpsButton = input.parentElement.querySelector("[data-use-current-location]");
  const gpsChoice = { gps: true, place_name: "📍 Use my current location" };
  const state = { matches: [], activeIndex: -1 };
  let timer;
  let controller;
  let sequence = 0;

  function choose(place) {
    if (place?.gps) {
      useCurrentLocation();
      return;
    }
    input.value = place.place_name || place.location || "";
    const address = form.querySelector('[name="address"]');
    const latitude = form.querySelector('[name="latitude"]');
    const longitude = form.querySelector('[name="longitude"]');
    if (address) address.value = place.address || "";
    if (latitude) latitude.value = place.lat ?? "";
    if (longitude) longitude.value = place.lon ?? "";
    closeCombobox(input, results);
    input.focus();
  }

  function renderPlaces(places = []) {
    results.replaceChildren();
    state.activeIndex = -1;
    state.matches = [gpsChoice, ...places];
    state.matches.forEach((place, index) => {
      const option = document.createElement("li");
      option.id = `${input.name}-place-${index}`;
      option.setAttribute("role", "option");
      option.setAttribute("aria-selected", "false");
      if (place.gps) {
        option.className = "gps-option";
        option.textContent = place.place_name;
      } else {
        const name = document.createElement("strong");
        name.textContent = place.place_name || place.location;
        const address = document.createElement("small");
        address.textContent = place.address || "";
        option.append(name, address);
      }
      option.addEventListener("pointerdown", (event) => event.preventDefault());
      option.addEventListener("click", () => choose(place));
      results.append(option);
    });
    results.hidden = false;
    input.setAttribute("aria-expanded", "true");
  }

  function pinnedLocation(latitude, longitude) {
    const lat = Number(latitude).toFixed(4);
    const lon = Number(longitude).toFixed(4);
    return `Pinned Location (${lat}, ${lon})`;
  }

  function applyPin(latitude, longitude, place = {}) {
    input.value = place.place_name || place.location || pinnedLocation(latitude, longitude);
    form.querySelector('[name="address"]').value = place.address || "";
    form.querySelector('[name="latitude"]').value = latitude;
    form.querySelector('[name="longitude"]').value = longitude;
    closeCombobox(input, results);
  }

  async function reverseGeocode(latitude, longitude) {
    const params = new URLSearchParams({ lat: String(latitude), lon: String(longitude) });
    const response = await fetch(`/api/geo/reverse?${params}`);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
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
      try {
        const place = await reverseGeocode(latitude, longitude);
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

  function search() {
    clearTimeout(timer);
    if (controller) controller.abort();
    const requestId = ++sequence;
    const query = input.value.trim();
    closeCombobox(input, results);
    renderPlaces();
    if (query.length < 2) {
      status.textContent = "Choose your current location or type a venue, branch, or stop.";
      return;
    }
    timer = setTimeout(async () => {
      if (!navigator.onLine) return;
      let cities = [];
      try { cities = JSON.parse(input.dataset.dayCities || "[]"); } catch { cities = []; }
      const cityTag = form.querySelector('[name="city_tag"]')?.value || "";
      const activeCity = cities.find((city) => city.name === cityTag) || cities[0];
      const params = new URLSearchParams({ q: query, city: activeCity?.name || "" });
      if (activeCity?.country_code) params.append("country", activeCity.country_code);
      else {
        try {
          JSON.parse(input.dataset.countries || "[]").forEach((country) => {
            params.append("country", country);
          });
        } catch (error) {
          console.warn("Could not derive countries for place search", error);
        }
      }
      controller = new AbortController();
      try {
        const response = await fetch(`/api/places?${params}`, { signal: controller.signal });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const places = await response.json();
        if (requestId !== sequence) return;
        renderPlaces(places);
      } catch (error) {
        if (error.name !== "AbortError") {
          renderPlaces();
          status.textContent = "Place search unavailable; you can use GPS or keep typing manually.";
        }
      }
    }, 350);
  }

  input.addEventListener("input", () => {
    const latitude = form.querySelector('[name="latitude"]');
    const longitude = form.querySelector('[name="longitude"]');
    if (latitude) latitude.value = "";
    if (longitude) longitude.value = "";
    search();
  });
  input.addEventListener("focus", () => search());
  gpsButton.addEventListener("click", useCurrentLocation);
  input.addEventListener("blur", () => closeCombobox(input, results));
  wireComboboxKeys(input, results, choose, state);
});

document.querySelectorAll("[data-trip-currency]").forEach((select) => {
  const form = select.closest("form");
  const marker = form.querySelector("[data-currency-manual]");
  select.addEventListener("change", () => {
    marker.value = "true";
  });
  form.addEventListener("countries-changed", () => {});
});

function setItemFormContext(form, mapCategory = false) {
  const type = form.querySelector('[name="item_type"]');
  const category = form.querySelector('[name="category"]');
  const details = form.querySelector(".optional-details");
  const stayFields = form.querySelectorAll('[data-field-group="stay"]');
  const bookingFields = form.querySelectorAll('[data-field-group="booking"]');
  if (!type || !category || !details) return;
  const defaults = JSON.parse(type.closest("[data-item-form-fields]").dataset.defaultCategory);
  const mapped = defaults[type.value];
  if (mapped && mapCategory) category.value = mapped;
  stayFields.forEach((field) => {
    field.hidden = !["accommodation", "rental"].includes(type.value);
  });
  bookingFields.forEach((field) => {
    field.hidden = !["accommodation", "rental", "transit", "ticket"].includes(type.value);
  });
  details.open = ["accommodation", "rental"].includes(type.value);
}

document.querySelectorAll("[data-item-form]").forEach((form) => {
  const type = form.querySelector('[name="item_type"]');
  const website = form.querySelector('[name="website"]');
  if (type) {
    type.addEventListener("change", () => setItemFormContext(form, true));
    setItemFormContext(form, false);
  }
  if (website) {
    website.addEventListener("blur", () => {
      const value = website.value.trim();
      if (!value || /^https?:\/\/$/i.test(value)) {
        website.value = "";
      } else if (!/^https?:\/\//i.test(value)) {
        website.value = `https://${value}`;
      }
    });

    document.addEventListener("invalid", (event) => {
      const field = event.target;
      if (!field.closest("[data-item-form]")) return;
      showToast(field.validationMessage || "Check the highlighted field and try again.");
      field.setAttribute("aria-invalid", "true");
    }, true);
  }
});

document.querySelectorAll("[data-quick-add]").forEach((button) => {
  button.addEventListener("click", () => {
    const panel = document.querySelector(
      `[data-add-item-panel="${button.dataset.dayId}"]`
    );
    if (!panel) return;
    panel.open = true;
    const form = panel.querySelector("[data-item-form]");
    const type = form.querySelector('[name="item_type"]');
    type.value = button.dataset.quickAdd;
    setItemFormContext(form, true);
    form.scrollIntoView({ behavior: "smooth", block: "center" });
    form.querySelector('[name="title"]').focus();
  });
});

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (event.defaultPrevented) return;
  if (!form.matches("[data-item-form]")) return;
  if (!form.reportValidity()) return;
  event.preventDefault();
  const errors = form.querySelector(".form-errors");
  errors.replaceChildren();
  form.querySelectorAll(".field-error").forEach((element) => element.remove());
  form.querySelectorAll('[aria-invalid="true"]').forEach((field) => {
    field.removeAttribute("aria-invalid");
  });
  const submit = form.querySelector('button[type="submit"]');
  submit.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: form.method,
      body: new FormData(form),
      headers: { Accept: "application/json", "X-Requested-With": "XMLHttpRequest" },
      redirect: "follow",
    });
    if (!response.ok) {
      let payload;
      try {
        payload = await response.json();
      } catch (_error) {
        throw new Error(`Request failed with HTTP ${response.status}`);
      }
      const messages = payload.errors || [{
        field: "form", message: payload.detail || "Could not save this item.",
      }];
      messages.forEach((error) => {
        const message = document.createElement("p");
        message.textContent = `${error.message}`;
        errors.append(message);
        const field = form.querySelector(`[name="${error.field}"]`);
        if (field) {
          field.setAttribute("aria-invalid", "true");
          const inline = document.createElement("small");
          inline.className = "field-error";
          inline.textContent = error.message;
          field.closest("label").append(inline);
          field.focus();
        }
      });
      const firstMessage = messages[0]?.message || "Check the highlighted fields.";
      showToast(firstMessage);
      return;
    }
    window.location.assign(response.url);
  } catch (error) {
    showToast(error.message || "The item could not be saved. Your entries are still here.");
    console.error("Dashboard form submission failed", error);
  } finally {
    submit.disabled = false;
  }
});
