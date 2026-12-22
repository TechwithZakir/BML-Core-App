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

self.addEventListener("notificationclick", (e) => {
	e.notification.close();
	const url = (e.notification.data && e.notification.data.url) || "/desk";
	e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
		for (const c of list) if (c.url.startsWith(self.location.origin) && "focus" in c) { c.navigate(url); return c.focus(); }
		return self.clients.openWindow(url);
	}));
});
