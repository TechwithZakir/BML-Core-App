// Sample DocType entry and edit page. The form is drawn from config.sections, so the same script
// works for any DocType: change config.doctype and the field list. It loads, saves, submits and
// cancels through frappe.client, so DocType permissions and the server's validate() still apply.
const root = page.main.jquery ? page.main.get(0) : page.main;
const $ = (s) => root.querySelector(s);
const $$ = (s) => Array.from(root.querySelectorAll(s));
const DT = config.doctype;
const bn = ui.lang() === "bn";
const state = { doc: null, list: [], dirty: false, busy: false };

if (ui.shell) ui.shell(page, { title: ui.t("heading", "Requests") });
$$("[data-t]").forEach((el) => (el.textContent = ui.t(el.dataset.t)));
$$("[data-act]").forEach((el) => (el.textContent = ui.t(el.dataset.act)));

const fields = [];
(config.sections || []).forEach((s) => (s.fields || []).forEach((f) => fields.push(f)));
const label = (o) => (bn && o.label_bn) || o.label || o.fieldname;
const today = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const status_of = (d) => (d && d.docstatus === 1 ? "Submitted" : d && d.docstatus === 2 ? "Cancelled" : "Draft");
const BADGE = { Draft: "draft", Submitted: "approved", Cancelled: "rejected" };
const status_badge = (s) => ui.badge(BADGE[s] || "draft", ui.t(s.toLowerCase(), s));

// ---- Form drawing -------------------------------------------------------------------------
function input_html(f) {
	const id = "sr-f-" + f.fieldname;
	const ph = f.placeholder ? ' placeholder="' + ui.esc(f.placeholder) + '"' : "";
	if (f.type === "select") {
		return '<select id="' + id + '" name="' + f.fieldname + '"><option value=""></option>' +
			(f.options || []).map((o) => '<option value="' + ui.esc(o) + '">' + ui.esc(o) + "</option>").join("") + "</select>";
	}
	if (f.type === "text") return '<textarea id="' + id + '" name="' + f.fieldname + '"' + ph + "></textarea>";
	if (f.type === "date") return '<input type="date" id="' + id + '" name="' + f.fieldname + '">';
	if (f.type === "currency") return '<input type="number" step="0.01" inputmode="decimal" class="sr-amount" id="' + id + '" name="' + f.fieldname + '"' + ph + ">";
	return '<input type="text" id="' + id + '" name="' + f.fieldname + '"' + ph + ">";
}

function draw_form() {
	$(".sr-form").innerHTML = (config.sections || []).map((s) =>
		'<section class="sr-section ui-card"><h4>' + ui.esc(label(s)) + '</h4><div class="sr-fields">' +
		(s.fields || []).map((f) =>
			'<div class="sr-field' + (f.wide ? " wide" : "") + '" data-field="' + f.fieldname + '">' +
			'<label for="sr-f-' + f.fieldname + '">' + ui.esc(label(f)) + (f.reqd ? '<span class="req" aria-hidden="true">*</span>' : "") + "</label>" +
			input_html(f) +
			(f.help ? '<span class="sr-help">' + ui.esc(f.help) + "</span>" : "") +
			'<span class="sr-err" aria-live="polite"></span></div>').join("") +
		"</div></section>").join("");
	$(".sr-form").addEventListener("input", (ev) => {
		set_dirty(true);
		const box = ev.target.closest(".sr-field");
		if (box && box.classList.contains("invalid")) validate_field(fields.find((f) => f.fieldname === box.dataset.field));
	});
}

function el(f) { return root.querySelector('[name="' + f.fieldname + '"]'); }

function fill(doc) {
	fields.forEach((f) => {
		const v = doc[f.fieldname];
		el(f).value = v == null ? (doc.__islocal && f.default != null ? f.default : "") : v;
	});
	const locked = doc.docstatus > 0;
	fields.forEach((f) => { const i = el(f); i.tagName === "SELECT" ? (i.disabled = locked) : (i.readOnly = locked); });
	$$(".sr-field").forEach((b) => { b.classList.remove("invalid"); b.querySelector(".sr-err").textContent = ""; });
}

function values() {
	const out = {};
	fields.forEach((f) => {
		let v = el(f).value;
		if (f.type === "currency") v = v === "" ? 0 : Number(v);
		out[f.fieldname] = v === "" ? null : v;
	});
	return out;
}

// ---- Validation (the server repeats these checks in UISampleRequest.validate) --------------
function validate_field(f) {
	if (!f) return true;
	const box = root.querySelector('[data-field="' + f.fieldname + '"]');
	const v = el(f).value.trim();
	let msg = "";
	const reqd = f.reqd || (f.reqd_if && Object.keys(f.reqd_if).every((k) => (root.querySelector('[name="' + k + '"]') || {}).value === f.reqd_if[k]));
	if (reqd && (!v || (f.type === "currency" && Number(v) === 0))) msg = ui.t("required", "This field is required.");
	else if (v && f.not_past && v < today()) msg = ui.t("not_past", "This date can't be in the past.");
	else if (v && f.min != null && Number(v) < f.min) msg = ui.t("min", "This can't be below") + " " + f.min + ".";
	box.classList.toggle("invalid", !!msg);
	box.querySelector(".sr-err").textContent = msg;
	el(f).setAttribute("aria-invalid", msg ? "true" : "false");
	return !msg;
}

function validate_all() {
	const bad = fields.filter((f) => !validate_field(f));
	if (bad.length) { banner(ui.t("fix", "Please fix the highlighted fields.")); el(bad[0]).focus(); }
	return !bad.length;
}

// ---- Header, list, banner -----------------------------------------------------------------
function banner(msg, kind) {
	const b = $(".sr-banner");
	b.hidden = !msg;
	b.textContent = msg || "";
	b.classList.toggle("info", kind === "info");
}

function set_dirty(v) {
	state.dirty = v;
	const d = $(".sr-dirty");
	d.hidden = !v;
	d.textContent = v ? "· " + ui.t("unsaved", "Unsaved changes") : "";
}

function draw_head() {
	const d = state.doc;
	const s = status_of(d);
	$(".sr-title").textContent = d.__islocal ? ui.t("new_title", "New request") : (d[config.title_field] || d.name) + " · " + d.name;
	$(".sr-status").innerHTML = status_badge(s);
	const steps = config.steps || ["Draft", "Submitted"];
	const at = Math.max(0, steps.indexOf(s));
	$(".sr-steps").innerHTML = steps.map((_, i) => "<i class=\"" + (s === "Cancelled" ? "" : i < at || (i === at && at === steps.length - 1) ? "done" : i === at ? "now" : "") + '"></i>').join("");
	$(".sr-meta").textContent = d.__islocal ? "" :
		ui.t("requested_by", "Requested by") + " " + (d.requested_by || d.owner) + " · " + ui.t("created", "Created") + " " + (d.creation || "").slice(0, 16) +
		" · " + ui.t("modified", "Last changed") + " " + (d.modified || "").slice(0, 16);
	const link = $(".sr-desk-link");
	link.hidden = !!d.__islocal;
	link.href = "/desk/" + DT.toLowerCase().replace(/ /g, "-") + "/" + encodeURIComponent(d.name || "");
	const act = (a) => root.querySelector('[data-act="' + a + '"]');
	act("save").hidden = d.docstatus !== 0;
	act("submit").hidden = d.docstatus !== 0;
	act("cancel").hidden = d.docstatus !== 1;
	if (d.docstatus > 0) banner(ui.t("read_only", "Submitted requests can't be edited."), "info"); else banner("");
	$$(".sr-items li[data-name]").forEach((li) => li.classList.toggle("on", li.dataset.name === d.name));
}

function draw_list() {
	const ul = $(".sr-items");
	if (!state.list.length) { ul.innerHTML = '<li class="sr-empty">' + ui.esc(ui.t("empty")) + "</li>"; return; }
	ul.innerHTML = state.list.map((r) =>
		'<li role="option" tabindex="0" data-name="' + ui.esc(r.name) + '" class="' + (state.doc && state.doc.name === r.name ? "on" : "") + '">' +
		"<b>" + ui.esc(r[config.title_field] || r.name) + "</b>" +
		'<span class="sr-row"><span>' + ui.esc(r.name) + " · " + ui.esc(r.request_type || "") + "</span>" + status_badge(status_of(r)) + "</span>" +
		'<span class="sr-row"><span>' + ui.esc(r.needed_by || "") + "</span><span>" + (r.amount ? ui.money(r.amount) : "") + "</span></span></li>").join("");
}

async function load_list() {
	state.list = (await ui.call("frappe.client.get_list", {
		doctype: DT, fields: ["name", config.title_field, "request_type", "needed_by", "amount", "docstatus", "modified"],
		order_by: "modified desc", limit_page_length: 30,
	})) || [];
	draw_list();
}

// ---- Actions --------------------------------------------------------------------------------
function new_doc() {
	state.doc = { doctype: DT, __islocal: 1, docstatus: 0 };
	fill(state.doc);
	draw_head();
	set_dirty(false);
	el(fields[0]).focus();
}

async function open_doc(name) {
	if (state.dirty && !(await ask(ui.t("discard", "Discard your unsaved changes?")))) return;
	state.doc = await ui.call("frappe.client.get", { doctype: DT, name: name });
	fill(state.doc);
	draw_head();
	set_dirty(false);
}

function ask(msg) {
	if (window.frappe && frappe.confirm) return new Promise((res) => frappe.confirm(ui.esc(msg), () => res(true), () => res(false)));
	return Promise.resolve(window.confirm(msg));
}

async function busy(fn) {
	if (state.busy) return;
	state.busy = true;
	$$(".sr-actions .sr-btn").forEach((b) => (b.disabled = true));
	try { await fn(); } catch (e) { banner(e.message || ui.t("error")); } finally {
		state.busy = false;
		$$(".sr-actions .sr-btn").forEach((b) => (b.disabled = false));
	}
}

async function save() {
	banner("");
	if (!validate_all()) return false;
	const body = Object.assign({}, state.doc.__islocal ? { doctype: DT } : state.doc, values());
	delete body.__islocal;
	state.doc = await ui.call(state.doc.__islocal ? "frappe.client.insert" : "frappe.client.save", { doc: body }, { silent: true });
	fill(state.doc);
	draw_head();
	set_dirty(false);
	ui.toast(ui.t("saved", "Saved") + " · " + state.doc.name);
	await load_list();
	return true;
}

async function submit() {
	if (!validate_all()) return;
	if (!(await ask(ui.t("confirm_submit")))) return;
	if (state.dirty || state.doc.__islocal) { if (!(await save())) return; }
	state.doc = await ui.call("frappe.client.submit", { doc: state.doc }, { silent: true });
	fill(state.doc);
	draw_head();
	ui.toast(ui.t("submitted", "Submitted") + " · " + state.doc.name);
	await load_list();
}

async function cancel_doc() {
	if (!(await ask(ui.t("confirm_cancel")))) return;
	await ui.call("frappe.client.cancel", { doctype: DT, name: state.doc.name }, { silent: true });
	state.doc = await ui.call("frappe.client.get", { doctype: DT, name: state.doc.name });
	fill(state.doc);
	draw_head();
	ui.toast(ui.t("cancelled", "Cancelled") + " · " + state.doc.name);
	await load_list();
}

draw_form();
root.querySelector('[data-act="new"]').addEventListener("click", () => new_doc());
root.querySelector('[data-act="save"]').addEventListener("click", () => busy(save));
root.querySelector('[data-act="submit"]').addEventListener("click", () => busy(submit));
root.querySelector('[data-act="cancel"]').addEventListener("click", () => busy(cancel_doc));
$(".sr-items").addEventListener("click", (ev) => { const li = ev.target.closest("li[data-name]"); if (li) busy(() => open_doc(li.dataset.name)); });
$(".sr-items").addEventListener("keydown", (ev) => {
	const li = ev.target.closest("li[data-name]");
	if (li && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); busy(() => open_doc(li.dataset.name)); }
});

new_doc();
load_list().then(() => { if (state.list.length) open_doc(state.list[0].name); }).catch(() => {});
return { refresh: load_list };
