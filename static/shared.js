(function initializeTripSyncHelpers(global) {
  function asText(value) {
    return String(value ?? "");
  }

  function normalizeText(value) {
    return asText(value).trim().toLocaleLowerCase();
  }

  function normalizeEmail(value) {
    return normalizeText(value);
  }

  function parseEmails(value) {
    return [...new Set(asText(value).split(/[,;\n]/)
      .map((email) => email.trim()).filter(Boolean))];
  }

  function validEmail(value) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(asText(value).trim());
  }

  function initializeEditingHints(scope = document) {
    const key = "tripsync-editing-hints-dismissed-v1";
    let dismissed = false;
    try {
      dismissed = localStorage.getItem(key) === "true";
    } catch (error) {
      console.warn("Could not read editing hint preference", error);
    }
    scope.querySelectorAll("[data-editing-hint]").forEach((hint) => {
      hint.hidden = dismissed;
      if (hint.dataset.hintInitialized === "true") return;
      hint.dataset.hintInitialized = "true";
      const dismiss = hint.querySelector("[data-dismiss-editing-hint]");
      dismiss?.addEventListener("click", () => {
        hint.hidden = true;
        try {
          localStorage.setItem(key, "true");
        } catch (error) {
          console.warn("Could not save editing hint preference", error);
        }
      });
    });
  }

  function amountValue(value) {
    const amount = Number(value);
    return Number.isFinite(amount) ? amount : 0;
  }

  function currencyValue(value, fallback = "EUR") {
    const currency = asText(value).trim().toUpperCase();
    return /^[A-Z]{3}$/.test(currency) ? currency : fallback;
  }

  function totalsByCurrency(items, currencyField = "currency") {
    return (Array.isArray(items) ? items : []).reduce((totals, item) => {
      const currency = currencyValue(item?.[currencyField]);
      totals[currency] = (totals[currency] || 0) + amountValue(item?.amount);
      return totals;
    }, {});
  }

  function expenseTotalsByCategoryCurrency(expenses) {
    const grouped = new Map();
    (Array.isArray(expenses) ? expenses : []).forEach((expense) => {
      const category = asText(expense?.category).trim() || "Other";
      const currency = currencyValue(expense?.currency);
      const key = `${category}\u0000${currency}`;
      const current = grouped.get(key) || { category, currency, amount: 0 };
      current.amount += amountValue(expense?.amount);
      grouped.set(key, current);
    });
    return [...grouped.values()];
  }

  function googleMapsUrl(location) {
    const query = asText(location).trim();
    if (!query) return "";
    return `https://www.google.com/maps/search/?${new URLSearchParams({ api: "1", query })}`;
  }

  function wazeUrl(location) {
    const query = asText(location).trim();
    if (!query) return "";
    return `https://waze.com/ul?${new URLSearchParams({ q: query, navigate: "yes" })}`;
  }

  function navigationLinks(location) {
    return { google: googleMapsUrl(location), waze: wazeUrl(location) };
  }

  function directionsLinks(origin, destination) {
    const start = asText(origin).trim();
    const end = asText(destination).trim();
    if (!start || !end) return { google: "", waze: "" };
    return {
      google: `https://www.google.com/maps/dir/?${new URLSearchParams({
        api: "1", origin: start, destination: end,
      })}`,
      waze: `https://waze.com/ul?${new URLSearchParams({
        from: start, to: end, navigate: "yes",
      })}`,
    };
  }

  function googleRouteUrl(stops, travelmode = "walking") {
    const locations = (Array.isArray(stops) ? stops : [])
      .map((stop) => asText(stop?.location ?? stop).trim()).filter(Boolean);
    if (locations.length < 2) return "";
    const mode = ["walking", "driving"].includes(travelmode) ? travelmode : "walking";
    const params = new URLSearchParams({
      api: "1",
      origin: locations[0],
      destination: locations.at(-1),
      travelmode: mode,
      hl: "en",
    });
    if (locations.length > 2) params.set("waypoints", locations.slice(1, -1).join("|"));
    return `https://www.google.com/maps/dir/?${params}`;
  }

  function escapeIcs(value) {
    return asText(value)
      .replace(/\\/g, "\\\\")
      .replace(/\n/g, "\\n")
      .replace(/,/g, "\\,")
      .replace(/;/g, "\\;");
  }

  function icsStamp(value) {
    return new Date(value).toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  }

  function buildIcsCalendar(trip, options = {}) {
    const timestamp = options.timestamp || new Date();
    const lines = [
      "BEGIN:VCALENDAR",
      "VERSION:2.0",
      "PRODID:-//TripSync//Cloud Itinerary//EN",
      "CALSCALE:GREGORIAN",
      `X-WR-CALNAME:${escapeIcs(trip?.title)}`,
    ];
    (trip?.days || []).forEach((day, dayIndex) => {
      (day?.activities || []).forEach((activity, activityIndex) => {
        const allDay = !activity?.time || activity?.is_timed === false;
        const dateValue = asText(day?.date).replace(/-/g, "");
        const start = allDay
          ? dateValue
          : `${dateValue}T${asText(activity.time).replace(":", "")}00`;
        const uid = activity?.id || `${trip?.id || trip?.access_key || "trip"}-${dayIndex}-${activityIndex}`;
        lines.push(
          "BEGIN:VEVENT",
          `UID:${escapeIcs(uid)}@tripsync.local`,
          `DTSTAMP:${icsStamp(timestamp)}`,
          `${allDay ? "DTSTART;VALUE=DATE" : "DTSTART"}:${start}`,
          `SUMMARY:${escapeIcs(activity?.title)}`,
          `LOCATION:${escapeIcs(activity?.address || activity?.location)}`,
          `DESCRIPTION:${escapeIcs(activity?.notes)}`,
          "END:VEVENT",
        );
      });
    });
    lines.push("END:VCALENDAR");
    return lines.join("\r\n");
  }

  global.TripSyncHelpers = Object.freeze({
    buildIcsCalendar,
    directionsLinks,
    expenseTotalsByCategoryCurrency,
    googleMapsUrl,
    googleRouteUrl,
    initializeEditingHints,
    navigationLinks,
    normalizeEmail,
    parseEmails,
    totalsByCurrency,
    validEmail,
    wazeUrl,
  });
})(globalThis);
