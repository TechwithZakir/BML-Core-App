// butterfly_core UI template engine: shared by the Desk page "ui" (/desk/ui/<screen>)
// and the full-screen web page (/ui/<screen>). Adapted from the rx.js reference loader.
//
// A screen's script runs as the body of a function with these variables in scope:
//   wrapper - the outer element of the screen
//   page    - the page: page.main (element), page.set_title(text); on Desk the full frappe app page
//   screen  - the screen name from the address
//   config  - the screen's config JSON (labels_en, labels_bn, tile, ...)
//   ui      - window.ui, set up once per session by the "ui-common" screen
// It may return an object with refresh() (user comes back) and destroy() (user leaves),
// or a promise of one.
/* eslint-disable no-new-func */
window.bfx_ui_engine = window.bfx_ui_engine || (function () {
	const E = { home_screen: "home", common_screen: "ui-common" };

	E.esc = function (s) {
		return String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
	};

	E.csrf = function () {
		return (window.frappe && frappe.csrf_token) || window.csrf_token || "";
	};

	// POST /api/method/<method>; resolves to r.message, rejects with an Error carrying exc_type.
	E.call = async function (method, args) {
		const res = await fetch("/api/method/" + method, {
			method: "POST",
			credentials: "same-origin",
			headers: { "Content-Type": "application/json", Accept: "application/json", "X-Frappe-CSRF-Token": E.csrf() },
			body: JSON.stringify(args || {}),
		});
		let data = {};
		try { data = await res.json(); } catch (e) { /* not JSON */ }
		if (!res.ok || data.exc_type || data.exception) {
			let msg = res.statusText || "Request failed";
			try {
				const sm = JSON.parse(data._server_messages || "[]");
				if (sm.length) msg = sm.map((m) => { try { return JSON.parse(m).message; } catch (e) { return m; } }).join("\n");
			} catch (e) { /* keep statusText */ }
			if (msg === (res.statusText || "Request failed") && data.exception) msg = String(data.exception).split(":").slice(1).join(":").trim() || msg;
			const err = new Error(String(msg).replace(/<[^>]+>/g, ""));
			err.exc_type = data.exc_type || "";
			err.status = res.status;
			throw err;
		}
		return data.message;
	};

	E.add_style = function (attr, value, css) {
		document.querySelectorAll("style[" + attr + "]").forEach((n) => n.remove());
		if (!css) return;
		const st = document.createElement("style");
		st.setAttribute(attr, value || "");
		st.textContent = css;
		document.head.appendChild(st);
	};

	// "ui-common" once per session into window.ui (shell, helpers, icons, EN/BN strings, theme).
	E.load_common = async function (ctx) {
		window.ui = window.ui || {};
		if (window.ui.__loaded) return window.ui;
		window.ui.__engine = E;
		window.ui.__ctx = ctx || {};
		let def = null;
		try {
			def = await E.call("butterfly_core.ui.api.get_screen", { screen: E.common_screen });
		} catch (e) {
			console.warn("[ui] ui-common not loaded", e);
		}
		if (!def) return window.ui;
		E.add_style("data-ui-common", "", def.style);
		try {
			new Function("ui", "config", "ctx", def.script || "")(window.ui, def.config || {}, ctx || {});
			window.ui.__common = def;
			window.ui.__loaded = true;
			if (typeof window.ui.ready === "function") await window.ui.ready();
		} catch (e) {
			console.error("[ui] Error in ui-common:", e);
		}
		return window.ui;
	};

	E.render_template = function (tpl, data) {
		if (!tpl) return "";
		if (/[{][{]|[{]%/.test(tpl) && window.frappe && typeof frappe.render_template === "function") {
			return frappe.render_template(tpl, data);
		}
		return tpl;
	};

	E.message = function (main, title, text) {
		main.innerHTML = '<div class="ui-message" style="padding:24px">' +
			'<h4 style="margin:0 0 8px">' + E.esc(title) + "</h4>" +
			'<div class="text-muted">' + E.esc(text) + "</div></div>";
	};

	E.error_panel = function (main, screen, err) {
		console.error('[ui] Error in screen "' + screen + '":', err);
		const box = document.createElement("div");
		box.className = "ui-error-panel";
		box.setAttribute("role", "alert");
		box.style.cssText = "margin:16px;padding:16px;border:1px solid #f1b5b5;border-left:5px solid #c0392b;border-radius:8px;background:#fff6f6;color:#5c1d1d";
		box.innerHTML = "<b>This screen has an error.</b> / <b>এই স্ক্রিনে একটি ত্রুটি আছে।</b><br>" +
			"<code style='white-space:pre-wrap'>" + E.esc(String((err && err.message) || err)) + "</code><br>" +
			"<small>Screen: " + E.esc(screen) + ". See the browser console (F12) for details. Other screens still work.</small>";
		main.prepend(box);
	};

	// Fetch and mount one screen. opts: {wrapper, main, page, screen, host, draft, is_current, set_title}
	E.mount = async function (opts) {
		const main = opts.main;
		E.add_style("data-ui-screen", "", "");
		let def = null;
		try {
			const args = { screen: opts.screen };
			if (opts.draft) args.draft = 1; else if (opts.host) args.host = opts.host;
			def = await E.call("butterfly_core.ui.api.get_screen", args);
		} catch (e) {
			if (opts.is_current && !opts.is_current()) return null;
			const t = window.ui && typeof window.ui.t === "function" ? window.ui.t : (k, d) => d;
			E.message(main, t("screen_unavailable", "Screen unavailable"),
				e && e.exc_type && e.exc_type !== "PermissionError" ? e.message
					: t("screen_unavailable_help", "It doesn't exist, is disabled, or your role can't open it."));
			return null;
		}
		if (opts.is_current && !opts.is_current()) return null; // a newer navigation happened meanwhile
		const ui = window.ui || {};
		ui.current = def;
		const lang = typeof ui.lang === "function" ? ui.lang() : "en";
		const title = (lang === "bn" && def.title_bn) || def.title || opts.screen;
		if (opts.set_title) opts.set_title(title);
		E.add_style("data-ui-screen", opts.screen, def.style);
		main.classList.add("ui-screen", "ui-screen-" + opts.screen.replace(/[^a-z0-9_-]/gi, "-"));
		let instance = null;
		try {
			main.innerHTML = E.render_template(def.template_html, { config: def.config || {}, screen: opts.screen, ui: ui });
			const run = new Function("wrapper", "page", "screen", "config", "ui", def.script || "");
			instance = run(opts.wrapper, opts.page, opts.screen, def.config || {}, ui) || null;
			if (instance && typeof instance.then === "function") {
				instance = await instance.catch((e) => { E.error_panel(main, opts.screen, e); return null; });
			}
		} catch (e) {
			E.error_panel(main, opts.screen, e);
			instance = null;
		}
		return instance;
	};

	E.destroy = function (instance) {
		if (instance && typeof instance.destroy === "function") {
			try { instance.destroy(); } catch (e) { console.error(e); }
		}
	};

	return E;
})();
