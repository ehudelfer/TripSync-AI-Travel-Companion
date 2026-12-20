const offlineNotice = document.getElementById("offline-notice");
const offlineSnapshot = document.body.dataset.offlineSnapshot === "true";

function updateOfflineState() {
  const offline = offlineSnapshot || !navigator.onLine;
  if (offlineNotice) {
    offlineNotice.hidden = !offline;
    offlineNotice.textContent = offlineSnapshot
      ? "Viewing a saved offline copy that may be out of date. Reload when connected to make changes."
      : "You are offline. Changes cannot be saved until you reconnect.";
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
  navigator.serviceWorker.register("/service-worker.js").then(() => navigator.serviceWorker.ready)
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
