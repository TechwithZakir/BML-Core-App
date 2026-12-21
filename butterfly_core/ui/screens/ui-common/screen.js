// ui-common: loaded once per session into window.ui by the loader, before any screen.
// In scope: ui (window.ui), config (this screen's config), ctx ({host, lang, theme_draft, ...}).
// Helpers: ui.call, ui.t, ui.lang, ui.money, ui.badge, ui.esc, ui.toast, ui.href, ui.shell, ui.icons,
// ui.apply_theme. P03 extends the shell (user menu, rail / bottom bar).
const E = ui.__engine;
const common_config = config || {};

ui.esc = E.esc;
ui.ctx = ctx;
ui.host = ctx.host || "desk";

ui.lang = function () {
	const l = (ctx.lang || (window.frappe && frappe.boot && frappe.boot.lang) || "en").toLowerCase();
	return l.startsWith("bn") ? "bn" : "en";
};

// Label from the current screen's config (labels_en / labels_bn), then ui-common's, then the fallback.
ui.t = function (key, fallback) {
	const k = ui.lang() === "bn" ? "labels_bn" : "labels_en";
	const cur = (ui.current && ui.current.config) || {};
	return (cur[k] && cur[k][key]) || (common_config[k] && common_config[k][key])
		|| (cur.labels_en && cur.labels_en[key]) || fallback || key;
};

ui.call = async function (method, args, opts) {
	try {
		return await E.call(method, args);
	} catch (e) {
		if (!(opts && opts.silent)) ui.toast(e.message || ui.t("error", "Something went wrong"), "error");
		throw e;
	}
};

// Amounts with Indian grouping: 12345678.5 -> 1,23,45,678.50
ui.money = function (v, decimals) {
	const dec = decimals == null ? 2 : decimals;
	const n = Number(v || 0);
	const parts = Math.abs(n).toFixed(dec).split(".");
	let int = parts[0];
	let last3 = int.slice(-3);
	const rest = int.slice(0, -3);
	if (rest) last3 = "," + last3;
	int = rest.replace(/\B(?=(\d{2})+(?!\d))/g, ",") + last3;
	return (n < 0 ? "-" : "") + int + (dec ? "." + parts[1] : "");
};

const BADGE = { approved: "green", done: "green", live: "green", open: "amber", pending: "amber", draft: "amber",
	rejected: "red", overdue: "red", error: "red", returned: "blue", code: "blue", override: "amber", revert: "blue" };
// Status pill: word plus colour (colour is never the only signal).
ui.badge = function (status, label) {
	const s = String(status || "").toLowerCase();
	return '<span class="ui-badge ui-badge-' + (BADGE[s] || "grey") + '">' + E.esc(label || status || "") + "</span>";
};

ui.toast = function (msg, kind) {
	if (window.frappe && frappe.show_alert) {
		frappe.show_alert({ message: E.esc(msg), indicator: kind === "error" ? "red" : "green" }, 5);
		return;
	}
	let t = document.querySelector(".ui-toast");
	if (!t) { t = document.createElement("div"); t.className = "ui-toast"; t.setAttribute("role", "status"); document.body.appendChild(t); }
	t.textContent = msg;
	t.classList.toggle("ui-toast-error", kind === "error");
	t.classList.add("on");
	clearTimeout(t.__h);
	t.__h = setTimeout(() => t.classList.remove("on"), 4000);
};

// Address of another screen for this host.
ui.href = function (screen, host) {
	const h = host || ui.host;
	return (h === "desk" ? "/desk/ui/" : "/ui/") + encodeURIComponent(screen).replace(/%2F/g, "/");
};
ui.go = function (screen) {
	if (ui.host === "desk" && window.frappe && frappe.set_route) frappe.set_route("ui", screen);
	else location.href = ui.href(screen);
};

ui.set_language = async function (lang) {
	try {
		await E.call("frappe.client.set_value", { doctype: "User", name: (window.frappe && frappe.session && frappe.session.user) || ctx.user, fieldname: "language", value: lang });
	} catch (e) { /* the user may not be allowed to edit their record; still switch for this page */ }
	location.reload();
};

ui.icons = {
	home: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M12 3 2 12h3v8h6v-6h2v6h6v-8h3z"/></svg>',
	screen: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M3 4h18v12H3zM8 20h8v-2H8z"/></svg>',
	check: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="m9 16-4-4-1.4 1.4L9 19 21 7l-1.4-1.4z"/></svg>',
	edit: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M3 17.2V21h3.8l11-11-3.8-3.8zM20.7 7a1 1 0 0 0 0-1.4l-2.3-2.3a1 1 0 0 0-1.4 0l-1.8 1.8 3.8 3.8z"/></svg>',
	palette: '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path fill="currentColor" d="M12 3a9 9 0 0 0 0 18c1 0 1.5-.8 1.5-1.5 0-.4-.2-.8-.4-1-.3-.3-.4-.6-.4-1 0-.8.7-1.5 1.5-1.5H16a5 5 0 0 0 5-5c0-4.4-4-8-9-8zM6.5 12a1.5 1.5 0 1 1 0-3 1.5 1.5 0 0 1 0 3zm3-4a1.5 1.5 0 1 1 0-3 1.5 1.5 0 0 1 0 3zm5 0a1.5 1.5 0 1 1 0-3 1.5 1.5 0 0 1 0 3zm3 4a1.5 1.5 0 1 1 0-3 1.5 1.5 0 0 1 0 3z"/></svg>',
};

// Minimal shell: a top bar with logo, title and the EN | BN switch. P03 builds the full shell.
ui.shell = function (page, opts) {
	const o = opts || {};
	const main = page.main && page.main.jquery ? page.main.get(0) : page.main;
	if (!main) return null;
	if (ui.host === "desk" && page.set_title) { page.set_title(o.title || ""); return main; }
	const bar = document.createElement("header");
	bar.className = "ui-topbar";
	bar.innerHTML = '<a class="ui-logo" href="' + ui.href("home") + '" aria-label="' + E.esc(ui.t("home", "Home")) + '"></a>' +
		'<b class="ui-topbar-title" data-ui-page-title>' + E.esc(o.title || document.title) + "</b>" +
		'<span data-ui-actions></span>' +
		'<button type="button" class="ui-lang">' + E.esc(ui.t("language", "বাংলা")) + "</button>";
	bar.querySelector(".ui-lang").onclick = () => ui.set_language(ui.lang() === "bn" ? "en" : "bn");
	main.parentNode.insertBefore(bar, main);
	return main;
};

// The site theme as CSS variables (UI Theme). The theme editor previews drafts with ctx.theme_draft.
ui.apply_theme = async function (draft) {
	try {
		const th = await E.call("butterfly_core.ui.api.get_theme", draft ? { draft: 1 } : {});
		E.add_style("data-ui-theme", draft ? "draft" : "live", th.css || "");
		ui.theme = th;
	} catch (e) {
		console.warn("[ui] theme not loaded", e);
	}
};
ui.ready = () => ui.apply_theme(!!ctx.theme_draft);
