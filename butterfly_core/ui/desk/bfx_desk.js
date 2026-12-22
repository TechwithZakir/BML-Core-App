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
	function status_of(frm) {
		const d = frm.doc;
		if (frm.meta.is_submittable) return d.docstatus === 1 ? ["Submitted", "good"] : d.docstatus === 2 ? ["Cancelled", "bad"] : ["Draft", "wait"];
		return d.status ? [d.status, kind_of(d.status)] : null;
	}

	function form_head(frm) {
		const d = frm.doc;
		const title = frm.is_new() ? __("New {0}", [__(frm.doctype)]) : (frm.meta.title_field && d[frm.meta.title_field]) || d.name;
		const st = frm.is_new() ? null : status_of(frm);
		const steps = frm.meta.is_submittable
			? '<div class="bfx-steps">' + (d.docstatus === 2 ? "<i></i><i></i>" : d.docstatus === 1 ? '<i class="done"></i><i class="done"></i>' : '<i class="now"></i><i></i>') + "</div>" : "";
		const meta = frm.is_new() ? "" : __("Created {0} by {1}", [frappe.datetime.str_to_user(d.creation), frappe.user.full_name(d.owner)]) +
			" · " + __("Last changed {0} by {1}", [frappe.datetime.str_to_user(d.modified), frappe.user.full_name(d.modified_by)]);
		return '<div class="bfx-form-title"><h3>' + esc(title) + (title !== d.name && !frm.is_new() ? ' <span class="bfx-form-name">' + esc(d.name) + "</span>" : "") +
			"</h3>" + (st ? '<span class="bfx-pill bfx-pill-' + st[1] + '">' + esc(__(st[0])) + "</span>" : "") +
			"</div>" + steps +
			(meta ? '<div class="bfx-form-meta">' + esc(meta) + "</div>" : "");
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

	function action_bar(frm, bar) {
		const d = frm.doc;
		const p = (frm.perm && frm.perm[0]) || {};
		const btn = (act, label, cls) => '<button type="button" class="btn btn-sm ' + cls + '" data-bfx-act="' + act + '">' + esc(__(label)) + "</button>";
		const out = [];
		if (d.docstatus === 1 && frm.meta.is_submittable && p.cancel) out.push(btn("cancel", "Cancel", "btn-default bfx-btn-danger"));
		if (d.docstatus === 0 && (frm.is_new() ? p.create : p.write)) out.push(btn("save", "Save", frm.meta.is_submittable ? "btn-default" : "btn-primary"));
		if (d.docstatus === 0 && frm.meta.is_submittable && p.submit && !frm.is_new()) out.push(btn("submit", "Submit", "btn-primary"));
		if (d.docstatus === 2 && p.amend && frm.meta.is_submittable) out.push(btn("amend", "Amend", "btn-primary"));
		bar.hidden = !out.length;
		bar.innerHTML = '<span class="bfx-actions-note">' + esc(d.docstatus === 1 ? __("Submitted records can't be edited.") : d.docstatus === 2 ? __("This record is cancelled.") : "") +
			'</span><span class="bfx-spacer"></span>' + out.join("");
		bar.onclick = (ev) => {
			const b = ev.target.closest("[data-bfx-act]");
			if (!b) return;
			const act = b.dataset.bfxAct;
			if (act === "save") frm.save();
			else if (act === "submit") frm.savesubmit();
			else if (act === "cancel") frm.savecancel();
			else if (act === "amend") frm.amend_doc();
		};
	}

	function decorate_form(frm) {
		if (!chosen(frm.doctype)) return;
		document.body.classList.add("bfx-layout");
		const page = frm.page && frm.page.wrapper && frm.page.wrapper.get ? frm.page.wrapper.get(0) : null;
		const layout_el = frm.layout && frm.layout.wrapper && frm.layout.wrapper.get ? frm.layout.wrapper.get(0) : null;
		if (!page || !layout_el) return;
		let head = layout_el.parentNode.querySelector(":scope > .bfx-form-head");
		if (!head) { head = document.createElement("div"); head.className = "bfx-form-head"; layout_el.parentNode.insertBefore(head, layout_el); }
		head.innerHTML = form_head(frm);
		let bar = layout_el.parentNode.querySelector(":scope > .bfx-form-actions");
		if (!bar) { bar = document.createElement("div"); bar.className = "bfx-form-actions"; layout_el.parentNode.insertBefore(bar, layout_el.nextSibling); }
		action_bar(frm, bar);
		const side = page.querySelector(".form-sidebar");
		if (side && !frm.meta.issingle) {
			let box = side.querySelector(":scope > .bfx-recent");
			if (!box) { box = document.createElement("div"); box.className = "bfx-recent"; side.insertBefore(box, side.firstChild); }
			recent(frm, box);
		}
	}

	function add_form_hooks() {
		// Frappe raises these for every form, so no DocType needs its own hook.
		$(document).on("form-refresh", (e, frm) => { if (frm && frm.doctype) decorate_form(frm); });
	}

	function start() {
		add_form_hooks();
		if (frappe.router && frappe.router.on) frappe.router.on("change", on_route);
		on_route();
	}
	if (frappe.boot && frappe.router) $(start); else $(document).on("app_ready", start);
})();
