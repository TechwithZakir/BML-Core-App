/* butterfly_core Desk script, served by butterfly_core.ui.api.desk_js (hooks.app_include_js).
   butterfly_core only holds the settings and the theme. Every DocType stays in its own app and module at
   Frappe's own addresses (for example /desk/stock/material-request/new); this script only redraws the page in place:
   - Form view: header card (title, status, step bar), section cards, recent records in the side panel,
     and a sticky Save / Submit / Cancel bar that calls the form's own actions.
   - List view: KPI cards and a dark title bar.
   body.bfx-layout scopes the theme's rules. It is on every Desk page except the list, report and form of the
   DocTypes the Site theme lists as keeping the stock look (frappe.boot.bfx_layout.exclude). */
(function () {
	if (window.bfx_desk_loaded || !window.frappe) return;
	window.bfx_desk_loaded = true;

	const excluded = () => ((frappe.boot && frappe.boot.bfx_layout) || {}).exclude || [];
	const chosen = (dt) => !!dt && !excluded().includes(dt);

	function on_route() {
		const r = frappe.get_route() || [];
		const view = r[0];
		const dt = view === "List" || view === "Form" || view === "Report" ? r[1] : null;
		document.body.classList.toggle("bfx-layout", !dt || chosen(dt));
		document.body.classList.toggle("bfx-app", ((frappe.boot.bfx_layout || {}).style || "App") === "App");
		document.body.classList.toggle("bfx-form", view === "Form");
		if (view === "List" && chosen(dt)) decorate_list(dt, 0);
	}

	// ---- list views: title bar and KPI cards --------------------------------------------------
	const ICON = {
		total: '<path d="M4 7h16v12H4zM9 7V5h6v2" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>',
		good: '<circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="m8.5 12 2.5 2.5 4.5-5" fill="none" stroke="currentColor" stroke-width="1.8"/>',
		wait: '<circle cx="12" cy="12" r="8" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M12 8v4l3 2" fill="none" stroke="currentColor" stroke-width="1.8"/>',
		bad: '<path d="M12 4 21 19H3z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M12 10v4m0 2.5v.5" stroke="currentColor" stroke-width="1.8"/>',
		mine: '<circle cx="12" cy="9" r="3.5" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M5 20c1-4 4-5.5 7-5.5s6 1.5 7 5.5" fill="none" stroke="currentColor" stroke-width="1.8"/>',
	};
	function kind_of(s) {
		const v = String(s || "").toLowerCase();
		if (/(complet|closed|approv|paid|active|enabled|submit|done|deliver|convert|resolved)/.test(v)) return "good";
		if (/(cancel|reject|overdue|expired|lost|disabled|fail|unpaid|blocked)/.test(v)) return "bad";
		return "wait";
	}
	const esc = (s) => frappe.utils.escape_html(String(s == null ? "" : s));
	function spark(series) {
		// A small filled trend line along the bottom of a KPI card; series is a count per day, oldest first.
		if (!series || !series.length) return "";
		const w = 200, h = 40, max = Math.max(1, ...series), step = w / Math.max(1, series.length - 1);
		const pts = series.map((v, i) => [i * step, h - 4 - (v / max) * (h - 12)]);
		const line = pts.map((p, i) => (i ? "L" : "M") + p[0].toFixed(1) + " " + p[1].toFixed(1)).join(" ");
		return '<svg class="bfx-spark" viewBox="0 0 ' + w + " " + h + '" preserveAspectRatio="none" aria-hidden="true">' +
			'<path d="' + line + " L" + w + " " + h + " L0 " + h + ' Z" fill="currentColor" opacity=".1"/>' +
			'<path d="' + line + '" fill="none" stroke="currentColor" stroke-width="1.6" opacity=".7" vector-effect="non-scaling-stroke"/></svg>';
	}
	function trend(series) {
		// This week's new records against last week's.
		if (!series || series.length < 14) return "";
		const sum = (a) => a.reduce((x, y) => x + y, 0);
		const now = sum(series.slice(-7)), before = sum(series.slice(-14, -7));
		if (!now && !before) return '<span class="bfx-kpi-trend">' + esc(__("No change this week")) + "</span>";
		const pct = before ? Math.round(((now - before) / before) * 100) : 100;
		return '<span class="bfx-kpi-trend"><b class="' + (pct < 0 ? "down" : "") + '">' + (pct < 0 ? "↓ " : "↑ ") + Math.abs(pct) + "%</b> " +
			esc(__("vs last week")) + "</span>";
	}
	const card = (c) => '<div class="bfx-kpi bfx-kpi-' + c.kind + '"><span class="bfx-kpi-icon"><svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">' +
		ICON[c.kind] + '</svg></span><span class="bfx-kpi-text"><span class="bfx-kpi-label">' + esc(c.label) + '</span><b class="bfx-kpi-value">' +
		esc(format_number(c.value, null, 0)) + "</b>" + trend(c.series) + "</span>" + spark(c.series) + "</div>";

	// New records per day over the last 14 days, in total and by status (or docstatus): one query per list.
	async function daily(dt, filters, key) {
		const days = 14, start = frappe.datetime.add_days(frappe.datetime.get_today(), -(days - 1));
		let rows = [];
		try {
			rows = await frappe.xcall("frappe.client.get_list", { doctype: dt, fields: ["creation"].concat(key ? [key] : []),
				filters: filters.concat([["creation", ">=", start]]), limit_page_length: 2000, order_by: "creation asc" });
		} catch (e) { rows = []; }
		const idx = (d) => frappe.datetime.get_day_diff(String(d).slice(0, 10), start);
		const out = { all: new Array(days).fill(0) };
		rows.forEach((r) => {
			const i = idx(r.creation);
			if (i < 0 || i >= days) return;
			out.all[i] += 1;
			if (key) { const k = String(r[key]); (out[k] = out[k] || new Array(days).fill(0))[i] += 1; }
		});
		return out;
	}

	function status_field(meta) {
		return meta.fields.find((f) => f.fieldname === "status" && f.fieldtype === "Select");
	}

	async function kpis(dt, filters) {
		const meta = frappe.get_meta(dt) || { fields: [] };
		const count = (extra) => frappe.xcall("frappe.client.get_count", { doctype: dt, filters: filters.concat(extra || []) }, "GET", { silent: true }).catch(() => 0);
		const status = status_field(meta);
		const key = status ? "status" : meta.is_submittable ? "docstatus" : null;
		const [total, series] = await Promise.all([count(), daily(dt, filters, key)]);
		const cards = [{ label: __("Total {0}", [__(dt)]), value: total, kind: "total", series: series.all }];
		const groups = [];
		try {
			if (status) {
				// One count per status option (no SQL aggregates through the API); the three biggest are shown.
				const options = String(status.options || "").split("\n").map((o) => o.trim()).filter(Boolean).slice(0, 12);
				const counts = await Promise.all(options.map((o) => count([["status", "=", o]]).then((n) => ({ status: o, count: n }))));
				counts.forEach((r) => groups.push({ label: r.status, filter: ["status", "=", r.status], count: r.count }));
				counts.filter((r) => r.count).sort((a, b) => b.count - a.count).slice(0, 3)
					.forEach((r) => cards.push({ label: __(r.status), value: r.count, kind: kind_of(r.status), series: series[r.status] }));
			} else if (meta.is_submittable) {
				const [d, s, c] = await Promise.all([count([["docstatus", "=", 0]]), count([["docstatus", "=", 1]]), count([["docstatus", "=", 2]])]);
				groups.push({ label: "Draft", filter: ["docstatus", "=", 0], count: d }, { label: "Submitted", filter: ["docstatus", "=", 1], count: s },
					{ label: "Cancelled", filter: ["docstatus", "=", 2], count: c });
				cards.push({ label: __("Draft"), value: d, kind: "wait", series: series["0"] }, { label: __("Submitted"), value: s, kind: "good", series: series["1"] },
					{ label: __("Cancelled"), value: c, kind: "bad", series: series["2"] });
			} else {
				const week = frappe.datetime.add_days(frappe.datetime.get_today(), -7);
				const [mine, recent] = await Promise.all([count([["owner", "=", frappe.session.user]]), count([["creation", ">=", week]])]);
				cards.push({ label: __("Created by me"), value: mine, kind: "mine" }, { label: __("Added this week"), value: recent, kind: "good", series: series.all });
			}
		} catch (e) { console.warn("[bfx] list KPIs", e); }
		return { total: total, cards: cards.slice(0, 4), groups: groups };
	}

	// The list's own filters, without the one a pill sets, so the counts stay those of the whole list.
	function base_filters(dt) {
		if (!(window.cur_list && cur_list.doctype === dt && cur_list.get_filters_for_args)) return [];
		const meta = frappe.get_meta(dt) || { fields: [] };
		const key = status_field(meta) ? "status" : meta.is_submittable ? "docstatus" : null;
		return (cur_list.get_filters_for_args() || []).filter((f) => !(key && f[1] === key && f[2] === "="));
	}
	function active_pill(dt) {
		if (!(window.cur_list && cur_list.doctype === dt && cur_list.get_filters_for_args)) return null;
		const f = (cur_list.get_filters_for_args() || []).find((x) => (x[1] === "status" || x[1] === "docstatus") && x[2] === "=");
		return f ? f[1] + "=" + f[3] : null;
	}
	async function pick(dt, filter) {
		if (!(window.cur_list && cur_list.doctype === dt && cur_list.filter_area)) return;
		const fa = cur_list.filter_area;
		for (const key of ["status", "docstatus"]) { try { await fa.remove(key); } catch (e) { /* not set */ } }
		if (filter) await fa.add([[dt, filter[0], filter[1], filter[2]]]);
	}

	let kpi_timer = null;
	function refresh_kpis(dt, wrap, bar) {
		clearTimeout(kpi_timer);
		kpi_timer = setTimeout(async () => {
			try {
				const r = await kpis(dt, base_filters(dt));
				wrap.innerHTML = r.cards.map(card).join("");
				const on = active_pill(dt);
				const pill = (label, n, key, f) => '<button type="button" class="' + (on === key ? "on" : "") + '" data-bfx-pill="' + esc(JSON.stringify(f)) + '">' +
					esc(label) + " (" + format_number(n, null, 0) + ")</button>";
				bar.innerHTML = pill(__("All"), r.total, null, null) +
					r.groups.map((g) => pill(__(g.label), g.count, g.filter[0] + "=" + g.filter[2], g.filter)).join("") +
					'<a class="bfx-list-report" href="/desk/' + frappe.router.slug(dt) + '/view/report">' + esc(__("Report view")) + " ›</a>";
			} catch (e) { console.warn("[bfx] list KPIs", e); }
		}, 250);
	}

	function decorate_list(dt, tries) {
		const page = frappe.container && frappe.container.page;
		const list = page && page.querySelector(".frappe-list");
		const main = page && page.querySelector(".layout-main-section");
		if (!list || !main) { if (tries < 30) setTimeout(() => decorate_list(dt, tries + 1), 150); return; }
		let wrap = main.querySelector(":scope > .bfx-kpis");
		if (!wrap) { wrap = document.createElement("div"); wrap.className = "bfx-kpis"; main.insertBefore(wrap, main.firstChild); }
		let bar = main.querySelector(":scope > .bfx-list-bar");
		if (!bar) {
			bar = document.createElement("div");
			bar.className = "bfx-list-bar";
			bar.addEventListener("click", (ev) => {
				const b = ev.target.closest("[data-bfx-pill]");
				if (b) pick(dt, JSON.parse(b.dataset.bfxPill || "null"));
			});
			main.insertBefore(bar, wrap.nextSibling);
		}
		refresh_kpis(dt, wrap, bar);
		const result = list.querySelector(".result");
		if (result && !result.__bfx_obs) {
			result.__bfx_obs = new MutationObserver(() => { if (document.body.classList.contains("bfx-layout")) refresh_kpis(dt, wrap, bar); });
			result.__bfx_obs.observe(result, { childList: true });
		}
	}

	// ---- form view, drawn in place ------------------------------------------
	// Header, route and action bar follow the Sommoti request-detail mock-up; the fields stay Frappe's own.
	const has_wf = (frm) => !!(frappe.model.has_workflow && frappe.model.has_workflow(frm.doctype));
	const wf_field = (frm) => (has_wf(frm) && frappe.workflow && frappe.workflow.get_state_fieldname ? frappe.workflow.get_state_fieldname(frm.doctype) : null) || "workflow_state";
	const who = (u) => (u ? frappe.user.full_name(u) : "");
	const when = (d) => (d ? frappe.datetime.str_to_user(d).replace(/:\d\d$/, "") : "");

	function status_of(frm) {
		const d = frm.doc;
		if (has_wf(frm) && d[wf_field(frm)]) return [d[wf_field(frm)], kind_of(d[wf_field(frm)])];
		if (frm.meta.is_submittable) return d.docstatus === 1 ? ["Submitted", "good"] : d.docstatus === 2 ? ["Cancelled", "bad"] : ["Draft", "wait"];
		return d.status ? [d.status, kind_of(d.status)] : null;
	}

	function form_head(frm) {
		const d = frm.doc;
		const title = frm.is_new() ? __("New {0}", [__(frm.doctype)]) : (frm.meta.title_field && d[frm.meta.title_field]) || d.name;
		const st = frm.is_new() ? null : status_of(frm);
		const tag = [frm.meta.module, frm.doctype].filter(Boolean).map((x) => __(x)).join(" · ");
		const sub = frm.is_new() ? __("Not saved yet") : [title !== d.name ? d.name : "",
			d.docstatus === 1 ? __("submitted {0}", [when(d.modified)]) : __("created {0} by {1}", [when(d.creation), who(d.owner)])].filter(Boolean).join(" · ");
		return '<div class="bfx-form-top"><span class="bfx-form-tag">' + esc(tag) + "</span>" +
			(st ? '<span class="bfx-pill bfx-pill-' + st[1] + '">' + esc(__(st[0])) + "</span>" : "") + "</div>" +
			'<h3 class="bfx-form-h">' + esc(title) + "</h3>" + '<div class="bfx-form-meta">' + esc(sub) + "</div>";
	}

	// The route: what has happened to the record, newest last, and what it waits for (hollow dot).
	async function route(frm, box) {
		const d = frm.doc;
		if (frm.is_new()) { box.hidden = true; return; }
		const steps = [{ done: true, title: __("Created"), who: who(d.owner), at: when(d.creation) }];
		let waiting = null;
		if (has_wf(frm)) {
			const logs = ((frm.get_docinfo && frm.get_docinfo()) || {}).workflow_logs || [];
			logs.slice().sort((x, y) => (x.creation > y.creation ? 1 : -1)).forEach((l) =>
				steps.push({ done: true, title: frappe.utils.html2text ? frappe.utils.html2text(l.content || "") : l.content, who: who(l.owner), at: when(l.creation) }));
			try {
				const t = await frappe.xcall("frappe.model.workflow.get_transitions", { doc: d });
				if (t && t.length) waiting = { title: t.map((x) => __(x.action)).join(" / "), note: __("Waiting since {0}", [when(d.modified)]) };
			} catch (e) { /* no transitions for this user */ }
		} else if (frm.meta.is_submittable) {
			if (d.docstatus >= 1) steps.push({ done: true, title: __("Submitted"), who: who(d.modified_by), at: when(d.modified) });
			if (d.docstatus === 2) steps.push({ done: true, bad: true, title: __("Cancelled"), who: who(d.modified_by), at: when(d.modified) });
			if (d.docstatus === 0) waiting = { title: __("Submit"), note: __("Draft since {0}", [when(d.modified)]) };
		} else if (d.modified !== d.creation) {
			steps.push({ done: true, title: __("Last changed"), who: who(d.modified_by), at: when(d.modified) });
		}
		const li = (s) => '<li class="' + (s.done ? (s.bad ? "bad" : "done") : "wait") + '"><b>' + esc(s.title) + "</b>" + (s.who ? " · " + esc(s.who) : "") +
			"<span>" + esc(s.at || s.note || "") + "</span></li>";
		box.hidden = false;
		box.innerHTML = '<div class="bfx-label">' + esc(__("Route")) + "</div><ol>" + steps.map(li).join("") + (waiting ? li(waiting) : "") + "</ol>";
	}

	function attachments(frm, box) {
		const files = (frm.attachments && frm.attachments.get_attachments && frm.attachments.get_attachments()) || [];
		box.hidden = !files.length || frm.is_new();
		box.innerHTML = '<div class="bfx-label">' + esc(__("Attachments")) + '</div><div class="bfx-chips">' +
			files.map((f) => '<a class="bfx-chip" target="_blank" rel="noopener" href="' + esc(f.file_url) + '">' + esc(f.file_name || f.file_url) + "</a>").join("") + "</div>";
	}

	// A bottom sheet to confirm an action, as in the mock-up.
	function confirm_sheet(title, sub, label, danger) {
		return new Promise((resolve) => {
			const el = document.createElement("div");
			el.className = "bfx-sheet-wrap";
			el.innerHTML = '<div class="bfx-sheet" role="dialog" aria-modal="true"><h4>' + esc(title) + "</h4><p>" + esc(sub) + "</p>" +
				'<button type="button" class="btn ' + (danger ? "bfx-btn-danger-solid" : "btn-primary") + '" data-ok>' + esc(label) + "</button>" +
				'<button type="button" class="btn btn-default" data-no>' + esc(__("Cancel")) + "</button></div>";
			const done = (v) => { el.remove(); resolve(v); };
			el.addEventListener("click", (ev) => { if (ev.target === el || ev.target.closest("[data-no]")) done(false); else if (ev.target.closest("[data-ok]")) done(true); });
			document.body.appendChild(el);
			el.querySelector("[data-ok]").focus();
		});
	}

	const DANGER = /(reject|return|cancel|decline|send back)/i;
	async function action_bar(frm, bar) {
		const d = frm.doc;
		const p = (frm.perm && frm.perm[0]) || {};
		const btn = (act, label, cls) => '<button type="button" class="btn ' + cls + '" data-bfx-act="' + esc(act) + '">' + esc(__(label)) + "</button>";
		const out = [];
		let wf = [];
		if (has_wf(frm) && !frm.is_new() && !frm.is_dirty()) {
			try { wf = (await frappe.xcall("frappe.model.workflow.get_transitions", { doc: d })) || []; } catch (e) { wf = []; }
			const seen = {};
			wf.forEach((t) => { if (!seen[t.action]) { seen[t.action] = 1; out.push(btn("wf:" + t.action, t.action, DANGER.test(t.action) ? "bfx-btn-danger" : "btn-primary")); } });
			out.sort((x, y) => (x.includes("bfx-btn-danger") ? 0 : 1) - (y.includes("bfx-btn-danger") ? 0 : 1));
		}
		if (d.docstatus === 0 && (frm.is_new() || frm.is_dirty() || !wf.length) && (frm.is_new() ? p.create : p.write))
			out.push(btn("save", "Save", frm.meta.is_submittable && !frm.is_new() ? "btn-default" : "btn-primary"));
		if (!has_wf(frm)) {
			if (d.docstatus === 0 && frm.meta.is_submittable && p.submit && !frm.is_new()) out.push(btn("submit", "Submit", "btn-primary"));
			if (d.docstatus === 1 && frm.meta.is_submittable && p.cancel) out.unshift(btn("cancel", "Cancel", "bfx-btn-danger"));
		}
		if (d.docstatus === 2 && p.amend && frm.meta.is_submittable) out.push(btn("amend", "Amend", "btn-primary"));
		bar.hidden = !out.length;
		bar.classList.toggle("bfx-many", out.length > 1);
		bar.innerHTML = '<span class="bfx-actions-note">' + esc(d.docstatus === 1 ? __("Submitted records can't be edited.") : d.docstatus === 2 ? __("This record is cancelled.") : "") +
			'</span><span class="bfx-spacer"></span>' + out.join("");
		document.body.classList.toggle("bfx-has-bar", !bar.hidden);
		bar.onclick = async (ev) => {
			const b = ev.target.closest("[data-bfx-act]");
			if (!b) return;
			const act = b.dataset.bfxAct;
			if (act.startsWith("wf:")) {
				const action = act.slice(3);
				const title = (frm.meta.title_field && d[frm.meta.title_field]) || d.name;
				if (!(await confirm_sheet(__("Confirm {0}", [__(action).toLowerCase()]), title + (title !== d.name ? " · " + d.name : ""), __(action), DANGER.test(action)))) return;
				frappe.dom.freeze();
				try { await frappe.xcall("frappe.model.workflow.apply_workflow", { doc: d, action: action }); await frm.reload_doc(); }
				finally { frappe.dom.unfreeze(); }
			} else if (act === "save") frm.save();
			else if (act === "submit") frm.savesubmit();
			else if (act === "cancel") frm.savecancel();
			else if (act === "amend") frm.amend_doc();
		};
	}

	function place(parent, cls, before) {
		let el = parent.querySelector(":scope > ." + cls);
		if (!el) { el = document.createElement("div"); el.className = cls; parent.insertBefore(el, before); }
		return el;
	}

	function decorate_form(frm) {
		if (!chosen(frm.doctype)) return;
		document.body.classList.add("bfx-layout");
		const page = frm.page && frm.page.wrapper && frm.page.wrapper.get ? frm.page.wrapper.get(0) : null;
		const layout_el = frm.layout && frm.layout.wrapper && frm.layout.wrapper.get ? frm.layout.wrapper.get(0) : null;
		if (!page || !layout_el) return;
		const parent = layout_el.parentNode;
		// A saved record the user can't change any more reads as label / value rows.
		const p = (frm.perm && frm.perm[0]) || {};
		document.body.classList.toggle("bfx-view", !frm.is_new() && (frm.doc.docstatus !== 0 || !p.write));
		place(parent, "bfx-form-head", layout_el).innerHTML = form_head(frm);
		const bar = place(parent, "bfx-form-actions", layout_el.nextSibling);
		const files = place(parent, "bfx-attach", bar);
		const rt = place(parent, "bfx-route", files);
		attachments(frm, files);
		route(frm, rt);
		action_bar(frm, bar);
		const side = page.querySelector(".form-sidebar");
		if (side && !frm.meta.issingle) recent(frm, place(side, "bfx-recent", side.firstChild));
	}

	async function recent(frm, box) {
		const tf = frm.meta.title_field && frm.meta.title_field !== "name" ? frm.meta.title_field : null;
		const fields = ["name", "modified"].concat(tf ? [tf] : [], frm.meta.is_submittable ? ["docstatus"] : [],
			frm.meta.fields.some((f) => f.fieldname === "status") ? ["status"] : []);
		let rows = [];
		try { rows = await frappe.xcall("frappe.client.get_list", { doctype: frm.doctype, fields: fields, order_by: "modified desc", limit_page_length: 8 }); } catch (e) { rows = []; }
		box.innerHTML = '<div class="bfx-recent-bar">' + esc(__("Recent records")) + "</div>" + (rows.length ? "<ul>" + rows.map((r) => {
			const s = frm.meta.is_submittable ? (r.docstatus === 1 ? ["Submitted", "good"] : r.docstatus === 2 ? ["Cancelled", "bad"] : ["Draft", "wait"]) : r.status ? [r.status, kind_of(r.status)] : null;
			return '<li class="' + (r.name === frm.doc.name ? "on" : "") + '"><a href="/desk/' + frappe.router.slug(frm.doctype) + "/" + encodeURIComponent(r.name) + '">' +
				"<b>" + esc((tf && r[tf]) || r.name) + "</b><span>" + esc(tf && r[tf] ? r.name : frappe.datetime.str_to_user(r.modified)) + "</span></a>" +
				(s ? '<span class="bfx-pill bfx-pill-' + s[1] + '">' + esc(__(s[0])) + "</span>" : "") + "</li>";
		}).join("") + "</ul>" : '<p class="bfx-recent-empty">' + esc(__("No records yet.")) + "</p>");
	}

	function add_form_hooks() {
		// Frappe raises these for every form, so no DocType needs its own hook.
		$(document).on("form-refresh", (e, frm) => { if (frm && frm.doctype) decorate_form(frm); });
		// Leaving a form: the view and action-bar classes belong to it only.
		if (frappe.router && frappe.router.on) frappe.router.on("change", () => {
			if ((frappe.get_route() || [])[0] !== "Form") document.body.classList.remove("bfx-view", "bfx-has-bar");
		});
	}



	// ---- installable app: manifest, offline worker, install and notification prompts --------------
	const PY = "butterfly_core.ui.pwa."; // for frappe.xcall, which adds /api/method/ itself
	const PWA = "/api/method/" + PY; // for links: manifest, icon, service worker
	const standalone = () => window.matchMedia("(display-mode: standalone)").matches || window.navigator.standalone === true;
	const is_ios = () => /iphone|ipad|ipod/i.test(navigator.userAgent);
	let install_event = null;

	function head_tags() {
		const add = (tag, attrs) => {
			if (document.head.querySelector(tag + "[" + Object.keys(attrs)[0] + '="' + Object.values(attrs)[0] + '"]')) return;
			const el = document.createElement(tag);
			Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
			document.head.appendChild(el);
		};
		const color = getComputedStyle(document.documentElement).getPropertyValue("--primary").trim() || "#1d6b43";
		if (!frappe.boot.bfx_pwa || frappe.boot.bfx_pwa.enabled !== false) add("link", { rel: "manifest", href: PWA + "manifest" });
		add("meta", { name: "theme-color", content: color });
		add("link", { rel: "apple-touch-icon", href: PWA + "icon?size=192" });
		add("meta", { name: "apple-mobile-web-app-capable", content: "yes" });
		add("meta", { name: "mobile-web-app-capable", content: "yes" });
		add("meta", { name: "apple-mobile-web-app-title", content: (frappe.boot.bfx_pwa && frappe.boot.bfx_pwa.name) || "BML" });
	}

	function banner(key, text, action, on_action) {
		if (localStorage.getItem("bfx-pwa-" + key) || document.querySelector(".bfx-pwa")) return;
		const el = document.createElement("div");
		el.className = "bfx-pwa";
		el.innerHTML = "<span>" + esc(text) + "</span>" + (action ? '<button type="button" class="btn btn-primary btn-sm" data-go>' + esc(action) + "</button>" : "") +
			'<button type="button" class="btn btn-sm bfx-pwa-x" aria-label="' + esc(__("Close")) + '">&times;</button>';
		el.addEventListener("click", async (ev) => {
			if (ev.target.closest(".bfx-pwa-x")) { localStorage.setItem("bfx-pwa-" + key, "1"); el.remove(); }
			else if (ev.target.closest("[data-go]")) { el.remove(); await on_action(); }
		});
		document.body.appendChild(el);
	}

	const b64 = (s) => { const p = "=".repeat((4 - (s.length % 4)) % 4); const r = atob((s + p).replace(/-/g, "+").replace(/_/g, "/")); return Uint8Array.from([...r].map((c) => c.charCodeAt(0))); };

	async function turn_on_push() {
		try {
			const cfg = await frappe.xcall(PY + "push_config");
			if (!cfg.enabled) return frappe.show_alert({ message: __("Push notifications aren't set up on this site yet."), indicator: "orange" });
			if ((await Notification.requestPermission()) !== "granted") return frappe.show_alert({ message: __("Notifications are blocked for this site in your browser settings."), indicator: "orange" });
			const reg = await navigator.serviceWorker.ready;
			const sub = (await reg.pushManager.getSubscription()) || (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64(cfg.public_key) }));
			await frappe.xcall(PY + "subscribe", { subscription: JSON.stringify(sub), device: navigator.userAgent });
			localStorage.setItem("bfx-pwa-push", "1");
			await frappe.xcall(PY + "send_test");
		} catch (e) {
			frappe.show_alert({ message: __("Couldn't turn on notifications: {0}", [e.message || e]), indicator: "red" });
		}
	}
	window.bfx_turn_on_push = turn_on_push;

	// ---- authenticator app set-up (two-factor sign-in without email) ---------------------------
	async function setup_authenticator() {
		const r = await frappe.xcall("butterfly_core.ui.mfa.setup");
		const d = new frappe.ui.Dialog({
			title: __("Set up your authenticator app"),
			fields: [
				{ fieldtype: "HTML", fieldname: "qr", options: '<div class="bfx-mfa"><ol><li>' + esc(__("Open Google Authenticator, Microsoft Authenticator or a similar app on your phone.")) +
					"</li><li>" + esc(__("Scan this code, or type the key below.")) + '</li></ol><img alt="QR code" src="data:image/svg+xml;base64,' + r.qr_svg + '">' +
					'<p class="bfx-mfa-key">' + esc(__("Key")) + ": <code>" + esc(r.secret.replace(/(.{4})/g, "$1 ").trim()) + "</code></p></div>" },
				{ fieldtype: "Data", fieldname: "code", label: __("Enter the 6-digit code the app shows"), reqd: 1 },
			],
			primary_action_label: __("Confirm"),
			primary_action: async (v) => {
				await frappe.xcall("butterfly_core.ui.mfa.confirm", { code: v.code });
				d.hide();
				frappe.boot.bfx_mfa = Object.assign(frappe.boot.bfx_mfa || {}, { enrolled: true });
				frappe.show_alert({ message: __("Authenticator app set up. You'll be asked for a code when you sign in."), indicator: "green" });
			},
		});
		d.show();
	}
	window.bfx_setup_authenticator = setup_authenticator;

	// Alert taps: the worker sends the record's address to an open app, or leaves it in a cache for a starting one.
	function open_from_alert(url) {
		if (typeof url !== "string" || !url.startsWith("/") || url.startsWith("//")) return;
		if (location.pathname + location.search === url) return;
		if (url.startsWith("/desk") && frappe.router && frappe.router.push_state) frappe.router.push_state(url);
		else location.assign(url);
	}
	async function open_pending() {
		if (!window.caches) return;
		try {
			const cache = await caches.open("bfx-nav");
			const hit = await cache.match("/__bfx_open");
			if (!hit) return;
			await cache.delete("/__bfx_open");
			const d = await hit.json();
			if (d && Date.now() - d.at < 120000) open_from_alert(d.url);
		} catch (e) { /* nothing waiting */ }
	}
	window.bfx_open_from_alert = open_from_alert;

	async function start_pwa() {
		head_tags();
		if ("serviceWorker" in navigator) {
			navigator.serviceWorker.addEventListener("message", (e) => e.data && e.data.type === "bfx-open" && open_from_alert(e.data.url));
			open_pending();
		}
		const mfa = frappe.boot.bfx_mfa || {};
		// Only while two-factor is switched on in the UI Theme (it is off; passkeys with Entra ID come later).
		if (mfa.site_on && mfa.required && !mfa.enrolled)
			banner("mfa-" + frappe.session.user, (mfa.site_on ? __("Your role signs in with a code from an authenticator app. Set it up now.") : __("Two-factor sign-in is coming. Set up your authenticator app now so you're ready.")), __("Set up"), setup_authenticator);
		if (!("serviceWorker" in navigator) || !window.isSecureContext) return;
		if (frappe.boot.bfx_pwa && frappe.boot.bfx_pwa.enabled === false) {
			// Installable app switched off in the UI Theme: remove the worker this browser may still have.
			(await navigator.serviceWorker.getRegistrations()).forEach((r) => r.active && /butterfly_core\.ui\.pwa\.sw/.test(r.active.scriptURL) && r.unregister());
			return;
		}
		try { await navigator.serviceWorker.register(PWA + "sw", { scope: "/" }); } catch (e) { return; }
		window.addEventListener("beforeinstallprompt", (e) => {
			e.preventDefault();
			install_event = e;
			banner("install", __("Install {0} on this device for quicker access.", [(frappe.boot.bfx_pwa && frappe.boot.bfx_pwa.name) || __("the app")]), __("Install"), async () => {
				install_event.prompt();
				await install_event.userChoice;
				install_event = null;
			});
		});
		const mobile = window.matchMedia("(max-width: 767.98px)").matches;
		if (mobile && is_ios() && !standalone())
			banner("ios", __("To install: tap Share, then Add to Home Screen."), null, null);
		if ("PushManager" in window && "Notification" in window && Notification.permission === "default" && (standalone() || mobile) && !localStorage.getItem("bfx-pwa-push"))
			setTimeout(() => banner("push", __("Get alerts for assignments, mentions and approvals on this device."), __("Turn on"), turn_on_push), 4000);
	}

	/* Link fields (Frappe's awesomplete lists): ArrowDown opens a closed list, Home / End / PageUp / PageDown jump
	   to the first / last row, the keys step over Frappe's "Filtered by ..." note, the highlighted row stays in view
	   and is read out by screen readers, and the list opens upwards when there is no room above the Save bar. */
	const AC_NOTE = 'p[title="filter_description__link_option"]';
	let ac_seq = 0;
	const ac_note = (row) => !!(row && row.querySelector(AC_NOTE));
	const ac_open = (ul) => !ul.hasAttribute("hidden") && ul.children.length > 0;
	function ac_parts(input) {
		const box = input && input.closest && input.closest(".awesomplete");
		const ul = box && box.querySelector(":scope > ul");
		return ul ? { box, ul } : null;
	}
	function ac_label(input, ul) {
		if (!ul.id) ul.id = "bfx-ac-" + ++ac_seq;
		input.setAttribute("role", "combobox");
		input.setAttribute("aria-autocomplete", "list");
		input.setAttribute("aria-controls", ul.id);
		input.setAttribute("aria-expanded", ac_open(ul) ? "true" : "false");
		ul.setAttribute("role", "listbox");
		[...ul.children].forEach((row, i) => {
			if (!row.id) row.id = ul.id + "-" + i;
			if (!row.getAttribute("role")) row.setAttribute("role", "option");
			if (ac_note(row)) row.setAttribute("aria-disabled", "true");
		});
		const on = ul.querySelector('[aria-selected="true"]');
		if (on) input.setAttribute("aria-activedescendant", on.id);
		else input.removeAttribute("aria-activedescendant");
	}
	function ac_place(input, ul) {
		ul.classList.remove("bfx-ac-up");
		if (!ac_open(ul)) return;
		const r = input.getBoundingClientRect();
		const bar = document.querySelector(".bfx-form-actions:not([hidden])");
		// The bar is position: fixed, so its offsetParent is always null: ask for its boxes to see whether it is shown.
		const floor = bar && bar.getClientRects().length ? Math.min(window.innerHeight, bar.getBoundingClientRect().top) : window.innerHeight;
		const need = Math.min(ul.scrollHeight, 320) + 8;
		const below = floor - r.bottom;
		if (below < need && r.top - 70 > below) ul.classList.add("bfx-ac-up");
	}
	function ac_sync(input) {
		const p = ac_parts(input);
		if (!p) return;
		ac_label(input, p.ul);
		ac_place(input, p.ul);
		const on = p.ul.querySelector('[aria-selected="true"]');
		if (on) { // scroll the list only, never the page
			const top = on.offsetTop, bottom = top + on.offsetHeight, ul = p.ul;
			if (top < ul.scrollTop) ul.scrollTop = top - 6;
			else if (bottom > ul.scrollTop + ul.clientHeight) ul.scrollTop = bottom - ul.clientHeight + 6;
		}
	}
	// Move the highlight by pressing the arrow key again on the input, so Frappe's own list keeps its place and Enter
	// picks the row shown. The list object sits on the control, not the input, so this also works in dialogs and tables.
	function ac_press(input, key, times) {
		const code = key === "ArrowDown" ? 40 : 38;
		for (let k = 0; k < times; k++) {
			const ev = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
			Object.defineProperty(ev, "keyCode", { get: () => code });
			Object.defineProperty(ev, "which", { get: () => code });
			ev.bfx_step = true;
			input.dispatchEvent(ev);
		}
	}
	function ac_go(input, ul, to) {
		const rows = [...ul.children];
		if (!rows.length) return false;
		const at = rows.findIndex((r) => r.getAttribute("aria-selected") === "true");
		const step = to === "last" ? -1 : 1;
		let i = to === "last" ? rows.length - 1 : 0;
		while (rows[i] && ac_note(rows[i])) i += step;
		if (!rows[i]) return false;
		if (at < 0) ac_press(input, "ArrowDown", i + 1);
		else if (i > at) ac_press(input, "ArrowDown", i - at);
		else if (i < at) ac_press(input, "ArrowUp", at - i);
		return true;
	}
	function keyboard_lists() {
		document.addEventListener("keydown", (ev) => {
			const input = ev.target;
			if (ev.bfx_step || !input || input.tagName !== "INPUT" || ev.altKey || ev.ctrlKey || ev.metaKey) return;
			const p = ac_parts(input);
			if (!p) return;
			if (ev.key === "ArrowDown" && !ac_open(p.ul)) {
				input.dispatchEvent(new Event("input", { bubbles: true })); // ask Frappe for the suggestions, as typing would
				ev.preventDefault();
			} else if (["Home", "End", "PageUp", "PageDown"].includes(ev.key) && ac_open(p.ul)) {
				if (ac_go(input, p.ul, ev.key === "End" || ev.key === "PageDown" ? "last" : "first")) ev.preventDefault();
			}
			setTimeout(() => {
				if ((ev.key === "ArrowDown" || ev.key === "ArrowUp") && ac_open(p.ul)) {
					const rows = [...p.ul.children];
					const at = rows.indexOf(p.ul.querySelector('[aria-selected="true"]'));
					if (ac_note(rows[at]) && rows[ev.key === "ArrowDown" ? at + 1 : at - 1]) ac_press(input, ev.key, 1);
				}
				ac_sync(input);
			}, 0);
		}, true);
		for (const name of ["awesomplete-open", "awesomplete-highlight", "awesomplete-close"])
			document.addEventListener(name, (ev) => setTimeout(() => ac_sync(ev.target), 0), true);
		// Suggestions arrive after a server call: label and place the list whenever it changes.
		new MutationObserver((list) => {
			const seen = new Set();
			for (const m of list) {
				const ul = m.target.closest ? m.target.closest(".awesomplete > ul") : null;
				const input = ul && ul.parentElement.querySelector("input");
				if (input && !seen.has(input)) { seen.add(input); ac_sync(input); }
			}
		}).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["hidden"] });
	}

	function start() {
		keyboard_lists();
		add_form_hooks();
		start_pwa();
		if (frappe.router && frappe.router.on) frappe.router.on("change", on_route);
		on_route();
	}
	if (frappe.boot && frappe.router) $(start); else $(document).on("app_ready", start);
})();
