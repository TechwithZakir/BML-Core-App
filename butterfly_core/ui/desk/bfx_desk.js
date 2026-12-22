/* butterfly_core Desk script, served by butterfly_core.ui.api.desk_js (hooks.app_include_js).
   Only DocTypes chosen on the Site theme screen ("DocTypes with the new layout", frappe.boot.bfx_layout)
   are changed; every other DocType keeps the default Desk look.
   - Their new/edit pages open in the shared doc-form layout (/desk/ui/doc-form?doctype=..&name=..),
     with a "Classic form" link back, and a "New layout" button on the classic form.
   - Their list views get KPI cards and a dark title bar; body.bfx-layout scopes the theme's list rules. */
(function () {
	if (window.bfx_desk_loaded || !window.frappe) return;
	window.bfx_desk_loaded = true;

	const layout = () => ((frappe.boot && frappe.boot.bfx_layout) || {}).doctypes || [];
	const chosen = (dt) => !!dt && layout().includes(dt);
	let classic = {};
	try { classic = JSON.parse(sessionStorage.getItem("bfx_classic") || "{}"); } catch (e) { classic = {}; }
	const keep = () => { try { sessionStorage.setItem("bfx_classic", JSON.stringify(classic)); } catch (e) { /* private mode */ } };

	window.bfx_open_classic = function (dt, name) {
		classic[dt] = 1;
		keep();
		if (name) frappe.set_route("Form", dt, name); else frappe.new_doc(dt);
	};
	window.bfx_open_layout = function (dt, name) {
		delete classic[dt];
		keep();
		frappe.set_route("ui", "doc-form", name ? { doctype: dt, name: name } : { doctype: dt });
	};

	function query_doctype() {
		try { return new URLSearchParams(location.search).get("doctype") || ""; } catch (e) { return ""; }
	}

	function on_route() {
		const r = frappe.get_route() || [];
		const view = r[0];
		const dt = view === "List" || view === "Form" || view === "Report" ? r[1] : view === "ui" && r[1] === "doc-form" ? query_doctype() || "*" : null;
		const on = dt === "*" || chosen(dt);
		document.body.classList.toggle("bfx-layout", !!on);
		if (view === "Form" && chosen(dt) && !classic[dt]) {
			const is_new = !r[2] || /^new-/.test(r[2]);
			const name = is_new ? "" : r[2];
			setTimeout(() => {
				// The classic form already made an unsaved local copy of a new record; drop it, or the
				// browser warns about unsaved changes when the user leaves the Desk.
				if (is_new && r[2] && frappe.model && frappe.model.remove_from_locals && locals[dt] && locals[dt][r[2]]) {
					try { frappe.model.remove_from_locals(dt, r[2]); } catch (e) { /* not fatal */ }
				}
				frappe.set_route("ui", "doc-form", name ? { doctype: dt, name: name } : { doctype: dt });
			}, 0);
			return;
		}
		if (view === "List" && on) decorate_list(dt, 0);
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
	const card = (c) => '<div class="bfx-kpi bfx-kpi-' + c.kind + '"><span class="bfx-kpi-icon"><svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true">' +
		ICON[c.kind] + '</svg></span><span class="bfx-kpi-text"><span class="bfx-kpi-label">' + esc(c.label) + '</span><b class="bfx-kpi-value">' +
		esc(format_number(c.value, null, 0)) + "</b></span></div>";

	async function kpis(dt, filters) {
		const meta = frappe.get_meta(dt) || { fields: [] };
		const count = (extra) => frappe.xcall("frappe.client.get_count", { doctype: dt, filters: filters.concat(extra || []) }, "GET", { silent: true }).catch(() => 0);
		const total = await count();
		const cards = [{ label: __("Total {0}", [__(dt)]), value: total, kind: "total" }];
		const status = meta.fields.find((f) => f.fieldname === "status" && f.fieldtype === "Select");
		try {
			if (status) {
				// One count per status option (no SQL aggregates through the API); the three biggest are shown.
				const options = String(status.options || "").split("\n").map((o) => o.trim()).filter(Boolean).slice(0, 12);
				const counts = await Promise.all(options.map((o) => count([["status", "=", o]]).then((n) => ({ status: o, count: n }))));
				counts.filter((r) => r.count).sort((a, b) => b.count - a.count).slice(0, 3)
					.forEach((r) => cards.push({ label: __(r.status), value: r.count, kind: kind_of(r.status) }));
			} else if (meta.is_submittable) {
				const [d, s, c] = await Promise.all([count([["docstatus", "=", 0]]), count([["docstatus", "=", 1]]), count([["docstatus", "=", 2]])]);
				cards.push({ label: __("Draft"), value: d, kind: "wait" }, { label: __("Submitted"), value: s, kind: "good" }, { label: __("Cancelled"), value: c, kind: "bad" });
			} else {
				const week = frappe.datetime.add_days(frappe.datetime.get_today(), -7);
				const [mine, recent] = await Promise.all([count([["owner", "=", frappe.session.user]]), count([["creation", ">=", week]])]);
				cards.push({ label: __("Created by me"), value: mine, kind: "mine" }, { label: __("Added this week"), value: recent, kind: "good" });
			}
		} catch (e) { console.warn("[bfx] list KPIs", e); }
		return { total: total, cards: cards.slice(0, 4) };
	}

	let kpi_timer = null;
	function refresh_kpis(dt, wrap, bar) {
		clearTimeout(kpi_timer);
		kpi_timer = setTimeout(async () => {
			const filters = window.cur_list && cur_list.doctype === dt && cur_list.get_filters_for_args ? cur_list.get_filters_for_args() : [];
			try {
				const r = await kpis(dt, filters || []);
				wrap.innerHTML = r.cards.map(card).join("");
				const n = bar.querySelector(".bfx-list-count");
				if (n) n.textContent = __("{0} records", [format_number(r.total, null, 0)]);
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
		let bar = list.querySelector(":scope > .bfx-list-bar");
		if (!bar) {
			bar = document.createElement("div");
			bar.className = "bfx-list-bar";
			bar.innerHTML = '<span class="bfx-list-title"><svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">' + ICON.total + "</svg> " +
				esc(__(dt)) + '</span><span class="bfx-list-count"></span><a class="bfx-list-report" href="/desk/' + frappe.router.slug(dt) + '/view/report">' +
				esc(__("Report view")) + " ›</a>";
			list.insertBefore(bar, list.firstChild);
		}
		refresh_kpis(dt, wrap, bar);
		const result = list.querySelector(".result");
		if (result && !result.__bfx_obs) {
			result.__bfx_obs = new MutationObserver(() => { if (document.body.classList.contains("bfx-layout")) refresh_kpis(dt, wrap, bar); });
			result.__bfx_obs.observe(result, { childList: true });
		}
	}

	// ---- classic form of a chosen DocType: a way back to the new layout -------------------------
	function add_form_buttons() {
		layout().forEach((dt) => {
			frappe.ui.form.on(dt, {
				refresh(frm) {
					// A record opened straight from its address loads the classic form without a route change.
					const r = frappe.get_route() || [];
					if (!classic[dt] && r[0] === "Form" && r[1] === dt) {
						const name = frm.is_new() ? "" : frm.doc.name;
						if (frm.is_new()) { try { frappe.model.remove_from_locals(dt, frm.doc.name); } catch (e) { /* not fatal */ } }
						setTimeout(() => frappe.set_route("ui", "doc-form", name ? { doctype: dt, name: name } : { doctype: dt }), 0);
						return;
					}
					frm.add_custom_button(__("New layout"), () => window.bfx_open_layout(dt, frm.is_new() ? "" : frm.doc.name));
				},
			});
		});
	}

	function start() {
		add_form_buttons();
		if (frappe.router && frappe.router.on) frappe.router.on("change", on_route);
		on_route();
	}
	if (frappe.boot && frappe.router) $(start); else $(document).on("app_ready", start);
})();
