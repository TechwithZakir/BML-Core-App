// Shared new/edit layout for any DocType chosen on the Site theme screen ("DocTypes with the new layout").
// The form is built from the DocType's own fields (Tab, Section and Column Breaks, child tables), so no
// per-DocType HTML is needed and the site theme styles it. Data goes through frappe.client, so DocType
// permissions and the server's validate() still apply. Address: /desk/ui/doc-form?doctype=X&name=Y
const API = "butterfly_core.ui.api.";
const root = page.main.jquery ? page.main.get(0) : page.main;
const q = (s, el) => (el || root).querySelector(s);
const qa = (s, el) => Array.from((el || root).querySelectorAll(s));
const LAYOUT = new Set(["Section Break", "Column Break", "Tab Break"]);
const NUM = new Set(["Int", "Float", "Currency", "Percent", "Rating"]);
const TEXT = new Set(["Small Text", "Text", "Long Text", "Text Editor", "Markdown Editor", "Code", "HTML Editor"]);
const st = { dt: null, meta: null, children: {}, perms: {}, doc: null, list: [], dirty: false, busy: false, tab: 0, layout: [] };
const user = (window.frappe && frappe.session && frappe.session.user) || (ui.ctx && ui.ctx.user) || "";
const __t = (k, f) => ui.t(k, f);

if (ui.shell) ui.shell(page, { title: __t("doctype", "DocType") });
qa("[data-t]").forEach((el) => (el.textContent = __t(el.dataset.t)));
qa("[data-act]").forEach((el) => (el.textContent = __t(el.dataset.act)));
q(".df-search").placeholder = __t("search", "Search");

// ---- helpers ---------------------------------------------------------------------------------
const today = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 10); };
const now = () => today() + " " + new Date().toTimeString().slice(0, 8);
const fmt = (s, a) => String(s).replace("{0}", a);
const opts = (f) => String(f.options || "").split("\n").map((s) => s.trim());
const tr = (s) => (window.__ ? __(s) : s);
function label(f) { return tr(f.label || f.fieldname); }

function status_kind(s) {
	const v = String(s || "").toLowerCase();
	if (/(complet|closed|approv|paid|active|enabled|submit|done|deliver|convert|success|resolved)/.test(v)) return "approved";
	if (/(cancel|reject|overdue|expired|lost|disabled|fail|unpaid|blocked)/.test(v)) return "rejected";
	if (/(return|hold)/.test(v)) return "returned";
	return "pending";
}
function status_of(d) {
	if (!d) return null;
	if (st.meta.is_submittable) return d.docstatus === 1 ? __t("submitted", "Submitted") : d.docstatus === 2 ? __t("cancelled", "Cancelled") : __t("draft", "Draft");
	return d.status || null;
}
function badge(d) {
	const s = status_of(d);
	if (!s) return "";
	const kind = st.meta.is_submittable ? (d.docstatus === 1 ? "approved" : d.docstatus === 2 ? "rejected" : "draft") : status_kind(s);
	return ui.badge(kind, tr(s));
}

function dep(expr, doc, parent) {
	if (!expr) return true;
	try {
		if (expr.startsWith("eval:")) return !!new Function("doc", "parent", "frappe", "return (" + expr.slice(5) + ");")(doc, parent || doc, window.frappe || {});
		return !!doc[expr];
	} catch (e) { return true; }
}

function default_of(f) {
	let v = f.default;
	if (v == null || v === "") return f.fieldtype === "Select" && !f.reqd ? undefined : f.fieldtype === "Select" ? opts(f)[0] || undefined : undefined;
	if (/^(today|__today)$/i.test(v)) return today();
	if (/^now$/i.test(v)) return now();
	if (v === "__user" || v === "user") return user;
	if (f.fieldtype === "Check" || NUM.has(f.fieldtype)) return Number(v) || 0;
	return v;
}

function new_doc_of(meta, extra) {
	const d = Object.assign({ doctype: meta.name, __islocal: 1, docstatus: 0 }, extra || {});
	meta.fields.forEach((f) => {
		if (LAYOUT.has(f.fieldtype)) return;
		if (f.fieldtype === "Table") { d[f.fieldname] = []; return; }
		const v = default_of(f);
		if (v !== undefined && d[f.fieldname] == null) d[f.fieldname] = v;
	});
	return d;
}

// ---- layout from the DocType's fields --------------------------------------------------------
function build_layout(meta) {
	const tabs = [];
	let tab = null, sec = null;
	const new_tab = (f) => { tab = { label: f ? label(f) : tr("Details"), sections: [] }; tabs.push(tab); sec = null; };
	const new_sec = (f) => { if (!tab) new_tab(); sec = { label: f && f.label ? label(f) : "", f: f || {}, cols: [[]] }; tab.sections.push(sec); };
	meta.fields.forEach((f) => {
		if (f.fieldtype === "Tab Break") { new_tab(f); return; }
		if (f.fieldtype === "Section Break") { new_sec(f); return; }
		if (!sec) new_sec();
		if (f.fieldtype === "Column Break") { sec.cols.push([]); return; }
		if (f.hidden) return;
		sec.cols[sec.cols.length - 1].push(f);
	});
	tabs.forEach((t) => (t.sections = t.sections.map((s) => Object.assign(s, { cols: s.cols.filter((c) => c.length) })).filter((s) => s.cols.length)));
	return tabs.filter((t) => t.sections.length);
}

// ---- inputs ----------------------------------------------------------------------------------
function input_html(f, id, compact) {
	const name = ' name="' + f.fieldname + '" data-ft="' + ui.esc(f.fieldtype) + '"';
	const idattr = id ? ' id="' + id + '"' : "";
	const t = f.fieldtype;
	if (t === "Select") return "<select" + idattr + name + ">" + opts(f).map((o) => '<option value="' + ui.esc(o) + '">' + ui.esc(tr(o) || "") + "</option>").join("") + "</select>";
	if (t === "Check") return '<input type="checkbox"' + idattr + name + ">";
	if (t === "Date") return '<input type="date"' + idattr + name + ">";
	if (t === "Datetime") return '<input type="datetime-local" step="1"' + idattr + name + ">";
	if (t === "Time") return '<input type="time" step="1"' + idattr + name + ">";
	if (NUM.has(t)) return '<input type="number" step="' + (t === "Int" || t === "Rating" ? "1" : "any") + '" inputmode="decimal"' + (t === "Currency" ? ' class="df-amount"' : "") + idattr + name + ">";
	if (TEXT.has(t) && !compact) return "<textarea" + idattr + name + (t === "Small Text" ? ' rows="3"' : ' rows="5"') + "></textarea>";
	if (t === "Link") return '<input type="text" autocomplete="off" list="df-dl-' + f.fieldname + '" data-link="' + ui.esc(f.options || "") + '"' + idattr + name + '><datalist id="df-dl-' + f.fieldname + '"></datalist>';
	return '<input type="text"' + idattr + name + ">";
}

function to_input(f, v) {
	if (v == null) return "";
	if (f.fieldtype === "Datetime") return String(v).replace(" ", "T").slice(0, 19);
	return String(v);
}
function from_input(f, el) {
	if (f.fieldtype === "Check") return el.checked ? 1 : 0;
	let v = el.value;
	if (f.fieldtype === "Datetime") v = v ? v.replace("T", " ") + (v.length === 16 ? ":00" : "") : "";
	if (NUM.has(f.fieldtype)) return v === "" ? null : f.fieldtype === "Int" || f.fieldtype === "Rating" ? parseInt(v, 10) : parseFloat(v);
	return v === "" ? null : v;
}
function set_input(el, f, v) {
	if (f.fieldtype === "Check") el.checked = !!Number(v);
	else el.value = to_input(f, v);
}

// ---- drawing ---------------------------------------------------------------------------------
function locked() { const d = st.doc; return d.docstatus > 0 || (!d.__islocal && !st.perms.write) || (d.__islocal && !st.perms.create); }
function is_ro(f, doc) {
	if (f.fieldtype === "Read Only" || f.fieldtype === "Attach" || f.fieldtype === "Attach Image") return true;
	if (doc.docstatus === 1 && f.allow_on_submit && st.perms.write) return !!f.read_only;
	return locked() || !!f.read_only || (f.read_only_depends_on && dep(f.read_only_depends_on, doc));
}

function field_html(f) {
	const id = "df-f-" + f.fieldname;
	if (f.fieldtype === "Table") {
		return '<div class="df-field df-table-field" data-field="' + f.fieldname + '"><label>' + ui.esc(label(f)) +
			(f.reqd ? '<span class="req">*</span>' : "") + ' <span class="ui-muted df-rowcount"></span></label>' +
			'<div class="df-table-wrap"></div>' +
			'<button type="button" class="df-btn df-add-row" data-add="' + f.fieldname + '">+ ' + ui.esc(__t("add_row")) + "</button>" +
			'<span class="df-err" aria-live="polite"></span></div>';
	}
	if (f.fieldtype === "Check") {
		return '<div class="df-field" data-field="' + f.fieldname + '"><label class="df-check">' + input_html(f, id) + " " + ui.esc(label(f)) + "</label>" +
			(f.description ? '<span class="df-help">' + ui.esc(tr(f.description)) + "</span>" : "") + '<span class="df-err"></span></div>';
	}
	return '<div class="df-field" data-field="' + f.fieldname + '"><label for="' + id + '">' + ui.esc(label(f)) +
		'<span class="req" hidden>*</span></label>' + input_html(f, id) +
		(f.fieldtype === "Attach" || f.fieldtype === "Attach Image" ? '<span class="df-help">' + ui.esc(__t("attach_note")) + "</span>" : "") +
		(f.description ? '<span class="df-help">' + ui.esc(tr(f.description)) + "</span>" : "") +
		'<span class="df-err" aria-live="polite"></span></div>';
}

function draw_form() {
	st.layout = build_layout(st.meta);
	if (st.tab >= st.layout.length) st.tab = 0;
	const tabs = q(".df-tabs");
	tabs.hidden = st.layout.length < 2;
	tabs.innerHTML = st.layout.map((t, i) => '<button type="button" role="tab" data-tab="' + i + '" class="' + (i === st.tab ? "on" : "") + '">' + ui.esc(t.label) + "</button>").join("");
	q(".df-form").innerHTML = st.layout.map((t, ti) => '<div class="df-tab" data-tabpane="' + ti + '"' + (ti === st.tab ? "" : " hidden") + ">" +
		t.sections.map((s) => '<section class="df-section ui-card' + (s.f.collapsible ? " collapsible collapsed" : "") + '"' +
			(s.f.depends_on ? ' data-dep="' + ui.esc(s.f.depends_on) + '"' : "") + ">" +
			(s.label ? "<h4>" + ui.esc(s.label) + "</h4>" : "") +
			'<div class="df-fields df-cols" style="grid-template-columns: repeat(' + s.cols.length + ', minmax(0, 1fr))">' +
			s.cols.map((c) => '<div class="df-col">' + c.map(field_html).join("") + "</div>").join("") + "</div></section>").join("") +
		"</div>").join("");
	fill();
}

function child_cols(table_dt) {
	const m = st.children[table_dt];
	if (!m) return [];
	const fields = m.fields.filter((f) => !LAYOUT.has(f.fieldtype) && !f.hidden && f.fieldtype !== "Table");
	const listed = fields.filter((f) => f.in_list_view);
	return (listed.length ? listed : fields.slice(0, 4)).slice(0, config.child_columns || 6);
}

function draw_table(f) {
	const box = q('[data-field="' + f.fieldname + '"]');
	const cols = child_cols(f.options);
	const rows = st.doc[f.fieldname] || (st.doc[f.fieldname] = []);
	const ro = is_ro(f, st.doc);
	box.querySelector(".df-rowcount").textContent = rows.length ? "· " + rows.length + " " + __t("rows") : "";
	box.querySelector(".df-table-wrap").innerHTML = '<table class="df-table"><thead><tr><th>#</th>' +
		cols.map((c) => "<th>" + ui.esc(label(c)) + (c.reqd ? " *" : "") + "</th>").join("") + (ro ? "" : "<th></th>") + "</tr></thead><tbody>" +
		rows.map((r, i) => '<tr data-row="' + i + '"><td class="df-idx">' + (i + 1) + "</td>" +
			cols.map((c) => '<td data-col="' + c.fieldname + '">' + input_html(c, null, true) + "</td>").join("") +
			(ro ? "" : '<td><button type="button" class="df-row-del" data-del="' + i + '" aria-label="' + ui.esc(__t("remove_row")) + '">×</button></td>') + "</tr>").join("") +
		"</tbody></table>";
	box.querySelector(".df-add-row").hidden = ro;
	qa("tr[data-row]", box).forEach((tr_) => {
		const r = rows[+tr_.dataset.row];
		cols.forEach((c) => {
			const el = tr_.querySelector('[name="' + c.fieldname + '"]');
			set_input(el, c, r[c.fieldname]);
			if (ro || c.read_only || c.fieldtype === "Read Only") { el.tagName === "SELECT" || el.type === "checkbox" ? (el.disabled = true) : (el.readOnly = true); }
		});
	});
}

function fill() {
	const d = st.doc;
	st.meta.fields.forEach((f) => {
		if (LAYOUT.has(f.fieldtype) || f.hidden) return;
		if (f.fieldtype === "Table") { draw_table(f); return; }
		const el = q('.df-form [name="' + f.fieldname + '"]');
		if (!el) return;
		set_input(el, f, d[f.fieldname]);
		const ro = is_ro(f, d);
		if (el.tagName === "SELECT" || el.type === "checkbox") el.disabled = ro; else el.readOnly = ro;
	});
	refresh_deps();
	qa(".df-field").forEach((b) => { b.classList.remove("invalid"); const e = b.querySelector(".df-err"); if (e) e.textContent = ""; });
}

function refresh_deps() {
	const d = st.doc;
	st.meta.fields.forEach((f) => {
		const box = q('.df-form [data-field="' + f.fieldname + '"]');
		if (!box) return;
		// Like the classic form: an empty read-only field is not shown.
		const empty_ro = f.fieldtype !== "Table" && (f.read_only || f.fieldtype === "Read Only") && (d[f.fieldname] == null || d[f.fieldname] === "");
		box.hidden = !dep(f.depends_on, d) || empty_ro;
		const req = box.querySelector(".req");
		if (req && f.fieldtype !== "Table") req.hidden = !(f.reqd || (f.mandatory_depends_on && dep(f.mandatory_depends_on, d)));
	});
	qa(".df-section").forEach((s) => {
		const visible = qa(".df-field", s).some((b) => !b.hidden);
		s.hidden = !visible || (s.dataset.dep && !dep(s.dataset.dep, d));
	});
}

// ---- header, list, banner --------------------------------------------------------------------
function banner(msg, kind) {
	const b = q(".df-banner");
	b.hidden = !msg;
	b.textContent = msg || "";
	b.classList.toggle("info", kind === "info");
}
function set_dirty(v) {
	st.dirty = v;
	const el = q(".df-dirty");
	el.hidden = !v;
	el.textContent = v ? "· " + __t("unsaved") : "";
}
function title_of(d) {
	const tf = st.meta.title_field;
	return (tf && d[tf]) || d.name;
}

function draw_head() {
	const d = st.doc;
	q(".df-title").textContent = d.__islocal ? fmt(__t("new_title"), tr(st.dt)) : title_of(d) === d.name ? d.name : title_of(d) + " · " + d.name;
	q(".df-status").innerHTML = d.__islocal ? "" : badge(d);
	const steps = q(".df-steps");
	steps.hidden = !st.meta.is_submittable;
	if (st.meta.is_submittable) steps.innerHTML = d.docstatus === 2 ? "<i></i><i></i>" : d.docstatus === 1 ? '<i class="done"></i><i class="done"></i>' : '<i class="now"></i><i></i>';
	q(".df-meta").textContent = d.__islocal ? "" : __t("created") + " " + String(d.creation || "").slice(0, 16) + " " + __t("by") + " " + (d.owner || "") +
		" · " + __t("modified") + " " + String(d.modified || "").slice(0, 16) + " " + __t("by") + " " + (d.modified_by || "");
	const act = (a) => q('[data-act="' + a + '"]');
	act("save").hidden = locked() && !(d.docstatus === 1 && st.perms.write && st.meta.fields.some((f) => f.allow_on_submit));
	act("submit").hidden = !st.meta.is_submittable || d.docstatus !== 0 || !st.perms.submit;
	act("cancel").hidden = !st.meta.is_submittable || d.docstatus !== 1 || !st.perms.cancel;
	act("new").hidden = !st.perms.create;
	act("new").textContent = __t("new") + " " + tr(st.dt);
	if (d.docstatus === 1) banner(__t("locked"), "info");
	else if (d.docstatus === 2) banner(__t("cancelled_note"), "info");
	else if (!d.__islocal && !st.perms.write) banner(__t("no_write"), "info");
	else banner("");
	qa(".df-items li[data-name]").forEach((li) => li.classList.toggle("on", li.dataset.name === d.name));
}

function draw_list() {
	const ul = q(".df-items");
	q(".df-count").textContent = st.list.length ? String(st.list.length) : "";
	if (!st.list.length) { ul.innerHTML = '<li class="df-empty">' + ui.esc(__t("empty")) + "</li>"; return; }
	ul.innerHTML = st.list.map((r) =>
		'<li role="option" tabindex="0" data-name="' + ui.esc(r.name) + '" class="' + (st.doc && st.doc.name === r.name ? "on" : "") + '">' +
		"<b>" + ui.esc(title_of(r)) + "</b>" +
		'<span class="df-row"><span>' + ui.esc(title_of(r) === r.name ? "" : r.name) + "</span>" + badge(r) + "</span>" +
		'<span class="df-row"><span>' + ui.esc(String(r.modified || "").slice(0, 16)) + "</span></span></li>").join("");
}

async function load_list() {
	const fields = ["name", "modified"];
	const tf = st.meta.title_field;
	if (tf && tf !== "name") fields.push(tf);
	if (st.meta.has_status) fields.push("status");
	if (st.meta.is_submittable) fields.push("docstatus");
	const txt = q(".df-search").value.trim();
	const args = { doctype: st.dt, fields: fields, order_by: "modified desc", limit_page_length: config.list_limit || 30 };
	if (txt) args.or_filters = [["name", "like", "%" + txt + "%"]].concat(tf && tf !== "name" ? [[tf, "like", "%" + txt + "%"]] : []);
	st.list = (await ui.call("frappe.client.get_list", args, { silent: true }).catch(() => [])) || [];
	draw_list();
}

// ---- validation ------------------------------------------------------------------------------
function check_value(f, v, doc, parent) {
	const req = f.reqd || (f.mandatory_depends_on && dep(f.mandatory_depends_on, doc, parent));
	if (req && (v == null || v === "" || (f.fieldtype === "Check" ? false : false))) return __t("required");
	if (v != null && v !== "" && NUM.has(f.fieldtype) && isNaN(Number(v))) return __t("number");
	if (v != null && f.non_negative && Number(v) < 0) return __t("negative");
	return "";
}

function validate_all() {
	let first = null;
	st.meta.fields.forEach((f) => {
		const box = q('.df-form [data-field="' + f.fieldname + '"]');
		if (!box || box.hidden || LAYOUT.has(f.fieldtype)) return;
		let msg = "";
		if (f.fieldtype === "Table") {
			const rows = st.doc[f.fieldname] || [];
			if (f.reqd && !rows.length) msg = __t("required");
			const cols = child_cols(f.options);
			qa("tr[data-row]", box).forEach((tr_) => {
				const r = rows[+tr_.dataset.row];
				cols.forEach((c) => {
					const bad = check_value(c, r[c.fieldname], r, st.doc);
					tr_.querySelector('[data-col="' + c.fieldname + '"]').classList.toggle("invalid", !!bad);
					if (bad && !msg) msg = label(c) + ": " + bad;
				});
			});
		} else if (!is_ro(f, st.doc)) {
			msg = check_value(f, st.doc[f.fieldname], st.doc);
		}
		box.classList.toggle("invalid", !!msg);
		box.querySelector(".df-err").textContent = msg;
		if (msg && !first) first = box;
	});
	if (first) {
		const pane = first.closest("[data-tabpane]");
		if (pane && +pane.dataset.tabpane !== st.tab) show_tab(+pane.dataset.tabpane);
		banner(__t("fix"));
		const el = first.querySelector("input,select,textarea");
		if (el) el.focus();
	}
	return !first;
}

// ---- actions ---------------------------------------------------------------------------------
function show_tab(i) {
	st.tab = i;
	qa(".df-tabs button").forEach((b) => b.classList.toggle("on", +b.dataset.tab === i));
	qa("[data-tabpane]").forEach((p) => (p.hidden = +p.dataset.tabpane !== i));
}

function ask(msg) {
	if (window.frappe && frappe.confirm) return new Promise((res) => frappe.confirm(ui.esc(msg), () => res(true), () => res(false)));
	return Promise.resolve(window.confirm(msg));
}

async function busy(fn) {
	if (st.busy) return;
	st.busy = true;
	qa(".df-actions .df-btn").forEach((b) => (b.disabled = true));
	try { await fn(); } catch (e) { banner(e.message || ui.t("error")); } finally {
		st.busy = false;
		qa(".df-actions .df-btn").forEach((b) => (b.disabled = false));
	}
}

function sync_url() {
	const p = new URLSearchParams();
	p.set("doctype", st.dt);
	if (st.doc && !st.doc.__islocal) p.set("name", st.doc.name);
	history.replaceState(history.state, "", location.pathname + "?" + p.toString());
}

function show_doc(doc) {
	st.doc = doc;
	draw_form();
	draw_head();
	set_dirty(false);
	sync_url();
}

async function open_doc(name) {
	if (st.dirty && !(await ask(__t("discard")))) return;
	show_doc(await ui.call("frappe.client.get", { doctype: st.dt, name: name }));
}

async function new_doc() {
	if (st.dirty && !(await ask(__t("discard")))) return;
	show_doc(new_doc_of(st.meta));
	const first = q(".df-form input:not([readonly]):not([type=checkbox]), .df-form select:not(:disabled), .df-form textarea:not([readonly])");
	if (first) first.focus();
}

function payload() {
	const body = Object.assign({}, st.doc);
	delete body.__islocal;
	return body;
}

async function save() {
	banner("");
	if (!validate_all()) return false;
	const method = st.doc.__islocal ? "frappe.client.insert" : "frappe.client.save";
	show_doc(await ui.call(method, { doc: payload() }, { silent: true }));
	ui.toast(__t("saved") + " · " + st.doc.name);
	await load_list();
	return true;
}

async function submit() {
	if (!validate_all()) return;
	if (!(await ask(__t("confirm_submit")))) return;
	if (st.dirty || st.doc.__islocal) { if (!(await save())) return; }
	show_doc(await ui.call("frappe.client.submit", { doc: payload() }, { silent: true }));
	ui.toast(__t("submitted") + " · " + st.doc.name);
	await load_list();
}

async function cancel_doc() {
	if (!(await ask(__t("confirm_cancel")))) return;
	await ui.call("frappe.client.cancel", { doctype: st.dt, name: st.doc.name }, { silent: true });
	show_doc(await ui.call("frappe.client.get", { doctype: st.dt, name: st.doc.name }));
	ui.toast(__t("cancelled") + " · " + st.doc.name);
	await load_list();
}

// ---- events ----------------------------------------------------------------------------------
const link_timers = {};
function link_suggest(el) {
	const target = el.dataset.link;
	if (!target) return;
	clearTimeout(link_timers[el.name]);
	link_timers[el.name] = setTimeout(async () => {
		const rows = await ui.call("frappe.client.get_list", { doctype: target, fields: ["name"], filters: el.value ? [["name", "like", "%" + el.value + "%"]] : [],
			order_by: "modified desc", limit_page_length: 10 }, { silent: true }).catch(() => []);
		const dl = el.parentNode.querySelector("datalist") || q("#" + CSS.escape(el.getAttribute("list") || ""));
		if (dl) dl.innerHTML = (rows || []).map((r) => '<option value="' + ui.esc(r.name) + '">').join("");
	}, 200);
}

q(".df-form").addEventListener("input", on_edit);
q(".df-form").addEventListener("change", on_edit);
function on_edit(ev) {
	const el = ev.target;
	if (!el.name) return;
	const tr_ = el.closest("tr[data-row]");
	if (tr_) {
		const tbox = el.closest("[data-field]");
		const tf = st.meta.fields.find((f) => f.fieldname === tbox.dataset.field);
		const c = child_cols(tf.options).find((x) => x.fieldname === el.name);
		st.doc[tf.fieldname][+tr_.dataset.row][c.fieldname] = from_input(c, el);
	} else {
		const f = st.meta.fields.find((x) => x.fieldname === el.name);
		if (!f) return;
		st.doc[f.fieldname] = from_input(f, el);
		const box = el.closest(".df-field");
		if (box && box.classList.contains("invalid")) { box.classList.remove("invalid"); box.querySelector(".df-err").textContent = ""; }
	}
	if (ev.type === "input" && el.dataset.link) link_suggest(el);
	if (!st.dirty) set_dirty(true);
	refresh_deps();
}
q(".df-form").addEventListener("focusin", (ev) => { if (ev.target.dataset && ev.target.dataset.link) link_suggest(ev.target); });
q(".df-form").addEventListener("click", (ev) => {
	const add = ev.target.closest("[data-add]");
	const del = ev.target.closest("[data-del]");
	const head = ev.target.closest(".df-section.collapsible > h4");
	if (add) {
		const f = st.meta.fields.find((x) => x.fieldname === add.dataset.add);
		const rows = st.doc[f.fieldname] || (st.doc[f.fieldname] = []);
		const m = st.children[f.options];
		rows.push(Object.assign(m ? new_doc_of(m) : { doctype: f.options, __islocal: 1 }, { parentfield: f.fieldname, parenttype: st.dt, idx: rows.length + 1 }));
		draw_table(f);
		set_dirty(true);
	} else if (del) {
		const f = st.meta.fields.find((x) => x.fieldname === del.closest("[data-field]").dataset.field);
		st.doc[f.fieldname].splice(+del.dataset.del, 1);
		st.doc[f.fieldname].forEach((r, i) => (r.idx = i + 1));
		draw_table(f);
		set_dirty(true);
	} else if (head) {
		head.parentNode.classList.toggle("collapsed");
	}
});
q(".df-tabs").addEventListener("click", (ev) => { const b = ev.target.closest("[data-tab]"); if (b) show_tab(+b.dataset.tab); });
q('[data-act="new"]').addEventListener("click", () => busy(new_doc));
q('[data-act="save"]').addEventListener("click", () => busy(save));
q('[data-act="submit"]').addEventListener("click", () => busy(submit));
q('[data-act="cancel"]').addEventListener("click", () => busy(cancel_doc));
q(".df-items").addEventListener("click", (ev) => { const li = ev.target.closest("li[data-name]"); if (li) busy(() => open_doc(li.dataset.name)); });
q(".df-items").addEventListener("keydown", (ev) => {
	const li = ev.target.closest("li[data-name]");
	if (li && (ev.key === "Enter" || ev.key === " ")) { ev.preventDefault(); busy(() => open_doc(li.dataset.name)); }
});
let search_timer = null;
q(".df-search").addEventListener("input", () => { clearTimeout(search_timer); search_timer = setTimeout(load_list, 250); });
q(".df-classic").addEventListener("click", (ev) => {
	ev.preventDefault();
	const name = st.doc && !st.doc.__islocal ? st.doc.name : "";
	if (window.bfx_open_classic) window.bfx_open_classic(st.dt, name);
	else location.href = "/desk/" + st.dt.toLowerCase().replace(/ /g, "-") + "/" + (name ? encodeURIComponent(name) : "new");
});
q(".df-doctype").addEventListener("change", (ev) => busy(() => open_doctype(ev.target.value, "")));

// ---- start -----------------------------------------------------------------------------------
async function open_doctype(dt, name) {
	if (st.dirty && !(await ask(__t("discard")))) { q(".df-doctype").value = st.dt || ""; return; }
	st.dirty = false;
	q(".df-none").hidden = !!dt;
	q(".df-grid").hidden = !dt;
	if (!dt) { q(".df-heading").textContent = __t("pick"); return; }
	const r = await ui.call(API + "doc_form_meta", { doctype: dt });
	Object.assign(st, { dt: dt, meta: r.meta, children: r.children || {}, perms: r.perms || {}, tab: 0 });
	q(".df-heading").textContent = tr(dt);
	q(".df-sub").textContent = st.meta.is_submittable ? tr("Submittable") : "";
	if (page.set_title) page.set_title(tr(dt));
	q(".df-search").value = "";
	if (name) await open_doc(name); else show_doc(new_doc_of(st.meta));
	await load_list();
}

async function start() {
	const params = new URLSearchParams(location.search);
	const list = (await ui.call(API + "layout_doctypes", {}, { silent: true }).catch(() => [])) || [];
	let dt = params.get("doctype") || "";
	if (dt && !list.includes(dt)) list.unshift(dt);
	const sel = q(".df-doctype");
	sel.innerHTML = '<option value="">' + ui.esc(__t("pick")) + "</option>" + list.map((d) => '<option value="' + ui.esc(d) + '">' + ui.esc(tr(d)) + "</option>").join("");
	if (!list.length) { q(".df-none").hidden = false; q(".df-none").textContent = __t("none"); q(".df-heading").textContent = __t("pick"); return; }
	dt = dt || list[0];
	sel.value = dt;
	await busy(() => open_doctype(dt, params.get("name") || ""));
}

start();
return { refresh: () => st.dt && load_list() };
