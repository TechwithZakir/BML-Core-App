// UI admin editor (sandbox only): screen list, code tabs (frappe Code controls), preview of the
// draft in an iframe, history with diff, publish (four eyes), revert and reset to code.
const API = "butterfly_core.ui.api.";
const root = page.main.jquery ? page.main.get(0) : page.main;
const $root = $(root);
const state = { screens: [], me: null, current: null, doc: null, controls: {}, tab: "html", is_admin: false, is_publisher: false };

$root.find("[data-t]").each(function () { this.textContent = ui.t(this.dataset.t); });
$root.find("[data-act]").each(function () { this.textContent = ui.t(this.dataset.act); });

const MODES = { html: "HTML", script: "JS", style: "CSS", config: "JSON" };
Object.keys(MODES).forEach((k) => {
	state.controls[k] = frappe.ui.form.make_control({
		parent: $root.find('[data-pane="' + k + '"]'),
		df: { fieldtype: "Code", fieldname: "uia_" + k, options: MODES[k], label: "", max_height: "420px", min_lines: 18 },
		render_input: true,
	});
	state.controls[k].refresh();
});

function status_html(s) {
	const out = [ui.badge("live", ui.t("live") + " v" + (s.live_version || 0))];
	if (s.override) out.push(ui.badge("override", ui.t("override")));
	if (s.code_newer) out.push(ui.badge("overdue", ui.t("code_newer")));
	if (s.draft_dirty) out.push(ui.badge("draft", ui.t("draft") + (s.last_edited_by ? " · " + s.last_edited_by : "")));
	if (!s.enabled) out.push(ui.badge("error", "disabled"));
	return out.join(" ");
}

function render_list() {
	const q = ($root.find(".uia-filter").val() || "").toLowerCase();
	const items = state.screens.filter((s) => !q || (s.name + " " + (s.title || "") + " " + (s.owner_app || "")).toLowerCase().includes(q));
	$root.find(".uia-screens").html(items.map((s) =>
		'<li role="option" tabindex="0" data-name="' + ui.esc(s.name) + '" class="' + (s.name === state.current ? "on" : "") + '">' +
		"<b>" + ui.esc(s.title || s.name) + '</b><span class="ui-muted">' + ui.esc(s.name) + " · " + ui.esc(s.owner_app || "") + "</span>" +
		'<span class="uia-flags">' + status_html(s) + "</span></li>").join(""));
}

async function load_list() {
	const r = await ui.call(API + "list_screens");
	Object.assign(state, { screens: r.screens, me: r.me, is_admin: r.is_admin, is_publisher: r.is_publisher });
	render_list();
}

function set_tab(tab) {
	state.tab = tab;
	$root.find("[data-tab]").removeClass("on").attr("aria-selected", "false");
	$root.find('[data-tab="' + tab + '"]').addClass("on").attr("aria-selected", "true");
	$root.find("[data-pane]").attr("hidden", true);
	$root.find('[data-pane="' + tab + '"]').attr("hidden", false);
	$root.find(".uia-history").attr("hidden", tab !== "history");
}

async function open_screen(name) {
	state.current = name;
	const d = await ui.call(API + "preview", { screen: name });
	state.doc = d;
	state.controls.html.set_value(d.template_html || "");
	state.controls.script.set_value(d.script || "");
	state.controls.style.set_value(d.style || "");
	state.controls.config.set_value(JSON.stringify(d.config || {}, null, 1));
	$root.find(".uia-empty").attr("hidden", true);
	$root.find(".uia-editor").attr("hidden", false);
	$root.find(".uia-title").text((d.title || name) + " · " + name);
	$root.find(".uia-pv-name").text(name);
	refresh_status();
	render_list();
	set_tab("html");
	reload_preview();
}

function refresh_status() {
	const s = state.screens.find((x) => x.name === state.current) || {};
	$root.find(".uia-status").html(status_html(s));
	const mine = s.last_edited_by === state.me;
	$root.find('[data-act="save"]').prop("disabled", !state.is_admin);
	$root.find('[data-act="publish"]').prop("disabled", !state.is_publisher || !s.draft_dirty || mine)
		.attr("title", mine ? ui.t("four_eyes") : "");
	$root.find('[data-act="reset"]').prop("disabled", !state.is_publisher);
}

function reload_preview() {
	if (!state.current) return;
	$root.find(".uia-preview").attr("src", "/ui/" + encodeURIComponent(state.current) + "?draft=1&_=" + Date.now());
}

async function save() {
	let cfg = state.controls.config.get_value() || "{}";
	try { JSON.parse(cfg); } catch (e) { frappe.msgprint(__("Config is not valid JSON: {0}", [e.message])); return; }
	await ui.call(API + "save_draft", {
		screen: state.current, html: state.controls.html.get_value() || "", script: state.controls.script.get_value() || "",
		style: state.controls.style.get_value() || "", config_json: cfg,
	});
	ui.toast(__("Draft saved"));
	await load_list();
	refresh_status();
	reload_preview();
}

function publish() {
	frappe.prompt({ fieldname: "note", fieldtype: "Small Text", label: ui.t("change_note"), reqd: 1 }, async (v) => {
		const r = await ui.call(API + "publish", { screen: state.current, change_note: v.note });
		ui.toast(__("Published version {0}", [r.version_no]));
		await load_list();
		refresh_status();
	}, ui.t("publish"));
}

function reset() {
	frappe.confirm(__("Publish the shipped files of {0} as a new version? The draft is replaced.", [state.current]), async () => {
		const r = await ui.call(API + "reset_to_code", { screen: state.current });
		ui.toast(__("Version {0} from code is live", [r.version_no]));
		await load_list();
		open_screen(state.current);
	});
}

function revert(version_no) {
	frappe.confirm(__("Publish version {0} again as a new version?", [version_no]), async () => {
		const r = await ui.call(API + "revert", { screen: state.current, version_no });
		ui.toast(__("Version {0} is live", [r.version_no]));
		await load_list();
		open_screen(state.current);
	});
}

// Line diff (LCS) between two texts, rendered as +/- lines.
function diff_lines(a, b) {
	const A = (a || "").split("\n"), B = (b || "").split("\n");
	if (A.length * B.length > 4000000) return '<div class="ui-muted">Too large to compare line by line.</div>';
	const n = A.length, m = B.length, L = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
	for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) L[i][j] = A[i] === B[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
	const out = [];
	let i = 0, j = 0;
	while (i < n && j < m) {
		if (A[i] === B[j]) { out.push([" ", A[i]]); i++; j++; }
		else if (L[i + 1][j] >= L[i][j + 1]) out.push(["-", A[i++]]);
		else out.push(["+", B[j++]]);
	}
	while (i < n) out.push(["-", A[i++]]);
	while (j < m) out.push(["+", B[j++]]);
	if (!out.some((x) => x[0] !== " ")) return "";
	return out.map((x) => '<div class="uia-d' + (x[0] === "+" ? "add" : x[0] === "-" ? "del" : "eq") + '">' + ui.esc(x[0] + " " + x[1]) + "</div>").join("");
}

function content_of(v) {
	return { html: v.template_html, script: v.script, style: v.style,
		config: JSON.stringify(typeof v.config_json === "string" ? JSON.parse(v.config_json || "{}") : (v.config || {}), null, 1) };
}

async function show_diff(version_no, against) {
	const v = await ui.call(API + "get_version", { screen: state.current, version_no });
	let other;
	if (against === "draft") {
		other = { html: state.controls.html.get_value(), script: state.controls.script.get_value(), style: state.controls.style.get_value(),
			config: state.controls.config.get_value() };
		try { other.config = JSON.stringify(JSON.parse(other.config || "{}"), null, 1); } catch (e) { /* keep text */ }
	} else {
		const s = state.screens.find((x) => x.name === state.current);
		other = content_of(await ui.call(API + "get_version", { screen: state.current, version_no: s.live_version }));
	}
	const base = content_of(v);
	const parts = ["html", "script", "style", "config"].map((k) => {
		const d = diff_lines(base[k], other[k]);
		return d ? "<h5>" + k + "</h5><div class='uia-diff'>" + d + "</div>" : "";
	}).join("");
	$root.find(".uia-diff-out").html("<b>v" + version_no + " → " + ui.esc(against === "draft" ? ui.t("draft") : ui.t("live")) + "</b>" + (parts || "<p>" + ui.t("same") + "</p>"));
}

async function show_history() {
	const rows = await ui.call(API + "history", { screen: state.current });
	set_tab("history");
	$root.find("[data-pane]").attr("hidden", true);
	$root.find(".uia-history").html(
		'<table class="table table-sm uia-hist"><thead><tr><th>v</th><th>Source</th><th>Published</th><th>Note</th><th>sha256</th><th></th></tr></thead><tbody>' +
		rows.map((r) => "<tr><td>" + r.version_no + "</td><td>" + ui.badge(r.source, r.source) + "</td><td>" + ui.esc(r.published_by) +
			'<br><span class="ui-muted">' + ui.esc(frappe.datetime.str_to_user(r.published_at)) + "</span></td><td>" + ui.esc(r.change_note || "") +
			'</td><td><code title="' + ui.esc(r.sha256) + '">' + ui.esc((r.sha256 || "").slice(0, 10)) + "</code></td><td class='uia-hist-act'>" +
			'<button class="btn btn-xs btn-default" data-diff="' + r.version_no + '" data-against="live">' + ui.t("with_live") + "</button> " +
			'<button class="btn btn-xs btn-default" data-diff="' + r.version_no + '" data-against="draft">' + ui.t("with_draft") + "</button> " +
			(state.is_publisher ? '<button class="btn btn-xs btn-default" data-revert="' + r.version_no + '">' + ui.t("revert") + "</button>" : "") +
			"</td></tr>").join("") + "</tbody></table><div class='uia-diff-out'></div>");
}

$root.on("click", ".uia-screens li", function () { open_screen(this.dataset.name); });
$root.on("keydown", ".uia-screens li", function (e) { if (e.key === "Enter") open_screen(this.dataset.name); });
$root.on("input", ".uia-filter", render_list);
$root.on("click", "[data-tab]", function () { set_tab(this.dataset.tab); });
$root.on("click", '[data-act="save"]', save);
$root.on("click", '[data-act="publish"]', publish);
$root.on("click", '[data-act="reset"]', reset);
$root.on("click", '[data-act="history"]', show_history);
$root.on("click", '[data-act="preview"]', reload_preview);
$root.on("click", "[data-diff]", function () { show_diff(+this.dataset.diff, this.dataset.against); });
$root.on("click", "[data-revert]", function () { revert(+this.dataset.revert); });

load_list().then(() => {
	const want = frappe.utils.get_url_arg && frappe.utils.get_url_arg("screen");
	if (want) open_screen(want);
});

return {
	refresh() { load_list().then(refresh_status); },
	destroy() { $root.off(); },
};
