// Site theme editor (sandbox only): one UI Theme for the whole site. Edits preview live in the
// iframe (sample screens loaded with ?theme_draft=1); Save keeps the draft, a different UI Publisher publishes.
const API = "butterfly_core.ui.api.";
const root = page.main.jquery ? page.main.get(0) : page.main;
const $root = $(root);
const TOKENS = [
	["primary_color", "Color"], ["secondary_color", "Color"], ["surface_color", "Color"], ["text_color", "Color"],
	["font_family", "Data"], ["radius", "Data"], ["spacing", "Data"], ["logo", "Data"],
	["app_name", "Data"], ["app_short_name", "Data"], ["app_icon", "Data"], ["pwa_enabled", "Select", "On\nOff"],
	["push_enabled", "Select", "On\nOff"], ["mfa_enabled", "Select", "On\nOff"], ["mfa_roles", "Small Text"], ["desk_style", "Select", "App\nWide"],
];
const VARS = { primary_color: "--ui-primary", secondary_color: "--ui-secondary", surface_color: "--ui-surface",
	text_color: "--ui-text", font_family: "--ui-font", radius: "--ui-radius", spacing: "--ui-space" };
const st = { controls: {}, info: null, layout: [] };

$root.find("[data-t]").each(function () { this.textContent = ui.t(this.dataset.t); });
$root.find("[data-act]").each(function () { this.textContent = ui.t(this.dataset.act); });

TOKENS.forEach(([k, type, options]) => {
	const wrap = $('<div class="uit-field"></div>').appendTo($root.find(".uit-tokens"));
	st.controls[k] = frappe.ui.form.make_control({
		parent: wrap, df: { fieldtype: type, options: options, fieldname: "uit_" + k, label: ui.t(k), change: () => push_preview() }, render_input: true,
	});
	st.controls[k].refresh();
	$(st.controls[k].$input).on("input", () => push_preview());
});
// Every DocType gets the form and list design; the DocTypes listed here keep the stock Frappe look.
st.controls.layout_pick = frappe.ui.form.make_control({
	parent: $root.find(".uit-layout-link"), df: { fieldtype: "Link", options: "DocType", fieldname: "uit_layout_pick", label: "",
		placeholder: ui.t("pick_doctype"), get_query: () => ({ filters: { istable: 0, issingle: 0 } }) }, render_input: true,
});
st.controls.layout_pick.refresh();

function draw_chips() {
	$root.find(".uit-chips").html(st.layout.length ? st.layout.map((d) =>
		'<li class="uit-chip">' + ui.esc(d) + ' <button type="button" class="uit-chip-x" data-remove="' + ui.esc(d) + '" aria-label="' +
		ui.esc(ui.t("remove")) + " " + ui.esc(d) + '">×</button></li>').join("") : '<li class="ui-muted">' + ui.esc(ui.t("no_layout")) + "</li>");
}

st.controls.global_css = frappe.ui.form.make_control({
	parent: $root.find(".uit-css"), df: { fieldtype: "Code", fieldname: "uit_global_css", options: "CSS", label: "", min_lines: 12,
		change: () => push_preview() }, render_input: true,
});
st.controls.global_css.refresh();

function clean(v) { return String(v || "").replace(/[{};<>\\]/g, ""); }

function values() {
	const t = {};
	TOKENS.forEach(([k]) => (t[k] = st.controls[k].get_value() || ""));
	t.layout_exclude = st.layout.join("\n");
	return t;
}

// Same output as butterfly_core.ui.common.theme_css, so the preview matches what publish produces.
function css_of(t, global_css) {
	const lines = Object.keys(VARS).filter((k) => (t[k] || "").trim()).map((k) => "  " + VARS[k] + ": " + clean(t[k].trim()) + ";");
	if ((t.logo || "").trim()) lines.push('  --ui-logo: url("' + clean(t.logo.trim()).replace(/"/g, "") + '");');
	return ":root {\n" + lines.join("\n") + "\n}\n" + (global_css || "");
}

let pv_timer = null;
function push_preview() {
	clearTimeout(pv_timer);
	pv_timer = setTimeout(() => {
		const frame = $root.find(".uit-preview").get(0);
		if (frame && frame.contentWindow) {
			frame.contentWindow.postMessage({ type: "bfx-ui-theme-preview", css: css_of(values(), st.controls.global_css.get_value()) }, location.origin);
		}
	}, 150);
}

function status_html(s) {
	const out = [ui.badge("live", "live v" + (s.live_version || 0)), ui.badge("code", "folder " + (s.site_role || "default"))];
	if (s.override) out.push(ui.badge("override", "override"));
	if (s.code_newer) out.push(ui.badge("overdue", "code is newer"));
	if (s.draft_dirty) out.push(ui.badge("draft", "draft" + (s.last_edited_by ? " · " + s.last_edited_by : "")));
	return out.join(" ");
}

async function load() {
	const r = await ui.call(API + "theme_history");
	st.info = r;
	TOKENS.forEach(([k]) => st.controls[k].set_value(r.draft[k] || ""));
	st.controls.global_css.set_value(r.draft.global_css || "");
	st.layout = String(r.draft.layout_exclude || "").split(/[\n,]/).map((x) => x.trim()).filter(Boolean);
	draw_chips();
	$root.find(".uit-status").html(status_html(r.status));
	const mine = r.status.last_edited_by === r.me;
	$root.find('[data-act="save"]').prop("disabled", !r.is_admin);
	$root.find('[data-act="publish"]').prop("disabled", !r.is_publisher || !r.status.draft_dirty || mine).attr("title", mine ? ui.t("four_eyes") : "");
	$root.find('[data-act="reset"]').prop("disabled", !r.is_publisher);
	return r;
}

async function load_samples() {
	const mine = (await ui.call("butterfly_core.ui.api.my_screens")).filter((s) => s.host !== "desk");
	const names = [...new Set([...(config.sample_screens || ["home"]), ...mine.map((s) => s.screen)])];
	$root.find(".uit-sample").html(names.map((n) => '<option value="' + ui.esc(n) + '">' + ui.esc(n) + "</option>").join(""));
	load_frame();
}

function load_frame() {
	const name = $root.find(".uit-sample").val() || "home";
	const frame = $root.find(".uit-preview");
	frame.off("load").on("load", () => push_preview());
	frame.attr("src", "/ui/" + encodeURIComponent(name) + "?theme_draft=1&_=" + Date.now());
}

$root.on("change", ".uit-sample", load_frame);
$root.on("click", '[data-act="add_doctype"]', () => {
	const dt = (st.controls.layout_pick.get_value() || "").trim();
	if (dt && !st.layout.includes(dt)) { st.layout.push(dt); draw_chips(); }
	st.controls.layout_pick.set_value("");
});
$root.on("click", "[data-remove]", function () {
	st.layout = st.layout.filter((d) => d !== this.dataset.remove);
	draw_chips();
});
$root.on("click", '[data-act="save"]', async () => {
	await ui.call(API + "save_theme_draft", { tokens: JSON.stringify(values()), global_css: st.controls.global_css.get_value() || "" });
	ui.toast(__("Theme draft saved"));
	await load();
	load_frame();
});
$root.on("click", '[data-act="publish"]', () => {
	frappe.prompt({ fieldname: "note", fieldtype: "Small Text", label: ui.t("change_note"), reqd: 1 }, async (v) => {
		const r = await ui.call(API + "publish_theme", { change_note: v.note });
		ui.toast(__("Theme version {0} is live", [r.version_no]));
		await load();
		ui.apply_theme(false);
	}, ui.t("publish"));
});
$root.on("click", '[data-act="reset"]', () => {
	frappe.confirm(__("Publish the shipped theme files as a new version? The draft is replaced."), async () => {
		const r = await ui.call(API + "reset_theme_to_code");
		ui.toast(__("Theme version {0} from code is live", [r.version_no]));
		await load();
		load_frame();
		ui.apply_theme(false);
	});
});
$root.on("click", '[data-act="history"]', async () => {
	const r = await load();
	const box = $root.find(".uit-history").attr("hidden", false);
	box.html('<table class="table table-sm"><thead><tr><th>v</th><th>Source</th><th>Published</th><th>Note</th><th></th></tr></thead><tbody>' +
		r.versions.map((v) => "<tr><td>" + v.version_no + "</td><td>" + ui.badge(v.source, v.source) + "</td><td>" + ui.esc(v.published_by) +
			'<br><span class="ui-muted">' + ui.esc(frappe.datetime.str_to_user(v.published_at)) + "</span></td><td>" + ui.esc(v.change_note || "") + "</td><td>" +
			(r.is_publisher ? '<button class="btn btn-xs btn-default" data-revert="' + v.version_no + '">' + ui.t("revert") + "</button>" : "") +
			"</td></tr>").join("") + "</tbody></table>");
});
$root.on("click", "[data-revert]", function () {
	const n = +this.dataset.revert;
	frappe.confirm(__("Publish theme version {0} again as a new version?", [n]), async () => {
		const r = await ui.call(API + "revert_theme", { version_no: n });
		ui.toast(__("Theme version {0} is live", [r.version_no]));
		await load();
		load_frame();
		ui.apply_theme(false);
	});
});

load().then(load_samples);
return { refresh: load, destroy() { $root.off(); clearTimeout(pv_timer); } };
