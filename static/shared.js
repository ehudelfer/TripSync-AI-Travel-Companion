(function initializeTripSyncHelpers(global) {
  function normalizeText(value) {
    return String(value || "").trim().toLocaleLowerCase();
  }

  function normalizeEmail(value) {
    return normalizeText(value);
  }

  function parseEmails(value) {
    return [...new Set(String(value || "").split(/[,;\n]/)
      .map((email) => email.trim()).filter(Boolean))];
  }

  function validEmail(value) {
    return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(String(value || "").trim());
  }

  global.TripSyncHelpers = Object.freeze({
    normalizeEmail,
    parseEmails,
    validEmail,
  });
})(globalThis);
