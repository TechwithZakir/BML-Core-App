// Home launcher: one tile per screen the user may open, grouped by app.
// P03 extends it (shell, user menu); tiles come from each screen's config_json.tile.
const root = page.main.jquery ? page.main.get(0) : page.main;
if (ui.shell) ui.shell(page, { title: ui.t("heading", "Your screens") });
root.querySelector("[data-ui-heading]").textContent = ui.t("heading", "Your screens");
const groupsEl = root.querySelector("[data-ui-groups]");
const timeout = config.badge_timeout_ms || 3000;

function with_timeout(p, ms) {
	return Promise.race([p, new Promise((_, rej) => setTimeout(() => rej(new Error("timeout")), ms))]);
}

function tile_html(t) {
	const lang = ui.lang();
	const title = (lang === "bn" && t.title_bn) || t.title;
	const desk_only = t.host === "desk" && ui.host !== "desk";
	const href = t.url || ui.href(t.screen, desk_only ? "desk" : null);
	return '<a class="ui-tile ui-card" href="' + ui.esc(href) + '" data-screen="' + ui.esc(t.screen || "") + '">' +
		'<span class="ui-tile-icon">' + (ui.icons[t.icon] || ui.icons.screen) + "</span>" +
		'<span class="ui-tile-title">' + ui.esc(title) + "</span>" +
		'<span class="ui-tile-badge" data-badge></span>' +
		(desk_only ? '<span class="ui-muted">' + ui.esc(ui.t("desk_only", "Opens in the desk")) + "</span>" : "") +
		"</a>";
}

async function load() {
	const tiles = (await ui.call("butterfly_core.ui.api.my_screens")) || [];
	(config.external_tiles || []).forEach((t) => tiles.push(Object.assign({ group: "Links" }, t)));
	if (!tiles.length) {
		groupsEl.innerHTML = '<p class="ui-muted">' + ui.esc(ui.t("empty", "No screens are set up for your roles yet.")) + "</p>";
		return;
	}
	const groups = {};
	tiles.forEach((t) => (groups[t.group || "Other"] = groups[t.group || "Other"] || []).push(t));
	groupsEl.innerHTML = Object.keys(groups).map((g) =>
		'<section class="ui-home-group"><h3>' + ui.esc(g) + '</h3><div class="ui-tiles">' + groups[g].map(tile_html).join("") + "</div></section>"
	).join("");
	if (ui.host === "desk") {
		groupsEl.querySelectorAll("a.ui-tile[data-screen]").forEach((a) => {
			const t = tiles.find((x) => x.screen === a.dataset.screen);
			if (t && t.host !== "web" && !t.url) a.addEventListener("click", (ev) => { ev.preventDefault(); ui.go(t.screen); });
		});
	}
	// Badges in parallel, each with a timeout; a failing badge leaves the tile without one.
	tiles.filter((t) => t.badge_method).forEach((t) => {
		with_timeout(ui.call(t.badge_method, {}, { silent: true }), timeout).then((n) => {
			const el = groupsEl.querySelector('a[data-screen="' + CSS.escape(t.screen) + '"] [data-badge]');
			if (el && n) el.innerHTML = ui.badge("open", String(n));
		}).catch((e) => console.warn("[home] badge failed", t.screen, e));
	});
}

load();
return { refresh: load };
