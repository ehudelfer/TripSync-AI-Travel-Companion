const SHELL_CACHE = "tripsync-shell-v17";
const PAGE_CACHE = "tripsync-pages-v2";
const MAX_SNAPSHOTS = 20;
const SCOPE_PATH = new URL(self.registration.scope).pathname.replace(/\/$/, "");
const APP_BASE = SCOPE_PATH || "";
const appUrl = (path) => `${APP_BASE}${path}`;
const SHELL_ASSETS = [
  appUrl("/static/styles.css"),
  appUrl("/static/app.js"),
  appUrl("/static/shared.js"),
  appUrl("/static/cloud-app.js"),
  appUrl("/agents/cloud_agent.js"),
  appUrl("/static/firebase-config.js"),
  appUrl("/static/manifest.json"),
  appUrl("/static/icon-192.png"),
  appUrl("/static/icon-512.png"),
  appUrl("/static/offline.html"),
  appUrl("/sample_data/sample_trip.json"),
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE)
      .then((cache) => cache.addAll(SHELL_ASSETS))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const names = await caches.keys();
    await Promise.all(names.filter(
      (name) => (
        (name.startsWith("tripsync-shell-") && name !== SHELL_CACHE)
        || (name.startsWith("tripsync-pages-") && name !== PAGE_CACHE)
      )
    ).map((name) => caches.delete(name)));
    await self.clients.claim();
  })());
});

function relativePath(url) {
  const path = url.pathname;
  if (!APP_BASE) return path;
  return path === APP_BASE ? "/" : path.slice(APP_BASE.length) || "/";
}

function isPage(url) {
  const path = relativePath(url);
  return path === "/" || /^\/trips\/\d+\/?$/.test(path)
    || /^\/api\/trips\/\d+\/itinerary\/?$/.test(path);
}

function snapshotKey(url) {
  const path = url.pathname !== `${APP_BASE}/`
    ? url.pathname.replace(/\/$/, "")
    : url.pathname;
  return new Request(url.origin + path);
}

async function saveSnapshot(request, response) {
  const url = new URL(request.url);
  const cache = await caches.open(PAGE_CACHE);
  const key = snapshotKey(url);
  if (response.status === 404 || response.status === 410) {
    const trip = relativePath(url).match(/^\/(?:api\/)?trips\/(\d+)(?:\/itinerary)?\/?$/);
    if (trip) {
      await Promise.all([
        cache.delete(new Request(`${url.origin}${appUrl(`/trips/${trip[1]}`)}`)),
        cache.delete(new Request(`${url.origin}${appUrl(`/api/trips/${trip[1]}/itinerary`)}`)),
      ]);
    } else {
      await cache.delete(key);
    }
    return;
  }
  if (/(?:^|,)\s*no-store\b/i.test(response.headers.get("Cache-Control") || "")) {
    await cache.delete(key);
    return;
  }
  const contentType = response.headers.get("Content-Type") || "";
  const expectedType = relativePath(url).startsWith("/api/") ? "application/json" : "text/html";
  if (!response.ok || !contentType.toLowerCase().includes(expectedType)
      || response.headers.get("Vary") === "*") return;
  await cache.put(key, response.clone());
  const keys = (await cache.keys()).filter(
    (item) => new URL(item.url).pathname !== `${APP_BASE}/`
  );
  while (keys.length > MAX_SNAPSHOTS) await cache.delete(keys.shift());
}

async function offlineResponse(request) {
  const url = new URL(request.url);
  const cache = await caches.open(PAGE_CACHE);
  const saved = await cache.match(snapshotKey(url));
  if (saved) {
    const headers = new Headers(saved.headers);
    headers.set("X-TripSync-Offline", "true");
    headers.set("Cache-Control", "no-store");
    headers.delete("Content-Length");
    headers.delete("Content-Encoding");
    let body = await saved.text();
    if (!relativePath(url).startsWith("/api/")) {
      body = body.replace("<body>", '<body data-offline-snapshot="true">');
    }
    return new Response(body, {
      status: saved.status,
      statusText: saved.statusText,
      headers,
    });
  }
  if (request.mode === "navigate") {
    const fallback = await caches.match(appUrl("/static/offline.html"));
    if (fallback) return fallback;
  }
  return new Response(JSON.stringify({
    detail: "No offline itinerary snapshot is available.",
  }), {
    status: 503,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
}

async function networkFirst(request) {
  let response;
  try {
    response = await fetch(request);
  } catch (error) {
    return offlineResponse(request);
  }
  try {
    await saveSnapshot(request, response);
  } catch (error) {
    console.error("Could not save an offline snapshot", error);
  }
  return response;
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (SHELL_ASSETS.includes(url.pathname)) {
    event.respondWith((async () => {
      const cache = await caches.open(SHELL_CACHE);
      try {
        const response = await fetch(request);
        if (response.ok) await cache.put(url.pathname, response.clone());
        return response;
      } catch (error) {
        const saved = await cache.match(url.pathname);
        if (saved) return saved;
        throw error;
      }
    })());
  } else if (isPage(url)) {
    event.respondWith(networkFirst(request));
  }
});

self.addEventListener("message", (event) => {
  if (!event.data || event.data.type !== "PRIME_OFFLINE_PAGES"
      || !event.source || !event.source.url) return;
  const current = new URL(event.source.url);
  if (current.origin !== self.location.origin) return;
  const paths = new Set([appUrl("/")]);
  const match = relativePath(current).match(/^\/trips\/(\d+)\/?$/);
  if (match) {
    paths.add(current.pathname);
    paths.add(appUrl(`/api/trips/${match[1]}/itinerary`));
  }
  event.waitUntil(Promise.all(Array.from(paths, async (path) => {
    try {
      const request = new Request(new URL(path, self.location.origin));
      const response = await fetch(request);
      await saveSnapshot(request, response);
    } catch (error) {
      console.error("Could not prepare an offline snapshot", error);
    }
  })));
});
