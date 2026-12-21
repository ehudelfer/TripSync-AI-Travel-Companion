const offlineNotice = document.getElementById("offline-notice");
const offlineSnapshot = document.body.dataset.offlineSnapshot === "true";
const CLOUD_CACHE_KEY = "tripsync-cloud-snapshots-v1";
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

function normalizeEmail(value) {
  return String(value || "").trim().toLocaleLowerCase();
}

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
      ? "Offline Mode — viewing a saved copy that may be out of date. Reload when connected."
      : "Offline Mode — changes cannot be saved until you reconnect.";
  }
  document.querySelectorAll('form button[type="submit"]').forEach((button) => {
    if (offline) {
      if (!button.disabled) {
        button.disabled = true;
        button.dataset.offlineDisabled = "true";
      }
    } else if (button.dataset.offlineDisabled === "true") {
      button.disabled = false;
      delete button.dataset.offlineDisabled;
    }
  });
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
      const participants = String(values.get("participants") || "").split(/[,;\n]/)
        .map((email) => email.trim()).filter(Boolean);
      if (!participants.length || participants.some((email) => !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email))) {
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
    event.preventDefault();
    updateOfflineState();
    return;
  }
  const message = event.target.dataset.confirm;
  if (message && !window.confirm(message)) {
    event.preventDefault();
  }
});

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
