/* Butterfly offline worker (served at scope "/").
   Caches the Desk's code and look so the app opens fast; never caches record data (/api is always live).
   Shows an offline page when a page can't load, and shows push notifications. */
const VERSION = "__VERSION__";
const SHELL = "bfx-shell-" + VERSION;
const OFFLINE_URL = "/api/method/butterfly_core.ui.pwa.offline";

self.addEventListener("install", (e) => {
	e.waitUntil(caches.open(SHELL).then((c) => c.add(new Request(OFFLINE_URL, { cache: "reload" }))).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
	e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k.startsWith("bfx-shell-") && k !== SHELL).map((k) => caches.delete(k))))
		.then(() => self.clients.claim()));
});

self.addEventListener("fetch", (e) => {
	const req = e.request;
	if (req.method !== "GET") return;
	const url = new URL(req.url);
	if (url.origin !== self.location.origin) return;
	// Pages: always from the network; the offline page when there is none.
	if (req.mode === "navigate") {
		e.respondWith(fetch(req).catch(() => caches.match(OFFLINE_URL)));
		return;
	}
	// Built code, styles, fonts and images: from the cache, refreshed in the background.
	if (url.pathname.startsWith("/assets/")) {
		e.respondWith(caches.open(SHELL).then((c) => c.match(req).then((hit) => {
			const net = fetch(req).then((res) => { if (res.ok) c.put(req, res.clone()); return res; }).catch(() => hit);
			return hit || net;
		})));
	}
	// Everything else (/api, files, reports) goes to the network untouched.
});

self.addEventListener("push", (e) => {
	let d = {};
	try { d = e.data ? e.data.json() : {}; } catch (err) { d = { title: e.data && e.data.text() }; }
	e.waitUntil(self.registration.showNotification(d.title || "Notification", {
		body: d.body || "", icon: d.icon, badge: d.badge, tag: d.tag, data: { url: d.url || "/desk" },
	}));
});

// A tap opens the record the alert is about. An app that is already open is brought forward and told the address
// (iOS has no WindowClient.navigate, and navigate() fails for a page this worker doesn't control). An app that is
// closed is opened there; iOS may start it on its start page instead, so the address also waits in a cache for the
// page to pick up when it starts.
const NAV_CACHE = "bfx-nav";
const NAV_KEY = "/__bfx_open";
const safe_url = (u) => (typeof u === "string" && u.startsWith("/") && !u.startsWith("//") ? u : "/desk");

self.addEventListener("notificationclick", (e) => {
	e.notification.close();
	const url = safe_url(e.notification.data && e.notification.data.url);
	e.waitUntil((async () => {
		const list = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
		const c = list.find((w) => w.url.startsWith(self.location.origin));
		if (c) {
			try { await c.focus(); } catch (err) { /* focus can be refused; the message still opens the record */ }
			c.postMessage({ type: "bfx-open", url });
			return;
		}
		const cache = await caches.open(NAV_CACHE);
		await cache.put(NAV_KEY, new Response(JSON.stringify({ url, at: Date.now() })));
		return self.clients.openWindow(new URL(url, self.location.origin).href);
	})());
});
