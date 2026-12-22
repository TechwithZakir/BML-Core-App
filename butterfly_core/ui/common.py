"""Shared rules of the UI template system (SDD section 9): edit mode, roles, content hashes."""

import hashlib
import json

import frappe
from frappe import _

UI_ADMIN = "UI Admin"
UI_PUBLISHER = "UI Publisher"
ROLES = (UI_ADMIN, UI_PUBLISHER)

SCREEN = "UI Screen"
SCREEN_VERSION = "UI Screen Version"
THEME = "UI Theme"
THEME_VERSION = "UI Theme Version"

COMMON_SCREEN = "ui-common"
HOME_SCREEN = "home"

# Theme tokens stored on UI Theme and in theme.json, in this order.
THEME_TOKENS = ("primary_color", "secondary_color", "surface_color", "text_color", "font_family", "radius", "spacing", "logo", "layout_exclude",
	"app_name", "app_short_name", "app_icon", "pwa_enabled", "push_enabled", "mfa_enabled", "mfa_roles", "desk_style")
# CSS variable each token becomes in ui-common.
THEME_CSS_VARS = {
	"primary_color": "--ui-primary",
	"secondary_color": "--ui-secondary",
	"surface_color": "--ui-surface",
	"text_color": "--ui-text",
	"font_family": "--ui-font",
	"radius": "--ui-radius",
	"spacing": "--ui-space",
}


def edit_mode() -> str:
	"""site_config ui_edit_mode: "sandbox" (development, sandbox, UAT) or "locked" (production)."""
	return "locked" if (frappe.conf.get("ui_edit_mode") or "sandbox").lower() == "locked" else "sandbox"


def is_locked() -> bool:
	return edit_mode() == "locked"


def refuse_if_locked():
	if is_locked() and not frappe.flags.ui_release_sync:
		frappe.throw(_("UI editing is locked on this site. Change screens and the theme in the sandbox and release them."),
			frappe.PermissionError, title=_("Locked"))


def site_role() -> str:
	"""Theme folder for this site: site_config bml_site_role (sommoti or apps); "default" when unset."""
	return (frappe.conf.get("bml_site_role") or "default").strip() or "default"


def require_role(role: str):
	if frappe.session.user == "Guest" or role not in frappe.get_roles():
		frappe.throw(_("You need the {0} role for this.").format(_(role)), frappe.PermissionError)


def parse_config(value) -> dict:
	"""config_json as a dict; "" or None is {}. Invalid JSON raises ValidationError."""
	if value in (None, ""):
		return {}
	if isinstance(value, dict):
		return value
	try:
		obj = json.loads(value)
	except ValueError as e:
		frappe.throw(_("Config JSON is not valid JSON: {0}").format(e), title=_("Invalid config"))
	if not isinstance(obj, dict):
		frappe.throw(_("Config JSON must be an object"), title=_("Invalid config"))
	return obj


def dump_config(value) -> str:
	"""Normalised JSON text: sorted keys, so equal configs give equal hashes."""
	return json.dumps(parse_config(value), sort_keys=True, ensure_ascii=False, indent=1)


def _sha(obj) -> str:
	text = json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
	return hashlib.sha256(text.encode("utf-8")).hexdigest()


def screen_hash(template_html, script, style, config) -> str:
	"""sha256 of a screen's content. Identical for the shipped files, the draft and every version row."""
	return _sha({"template_html": template_html or "", "script": script or "", "style": style or "",
		"config": parse_config(config)})


def theme_tokens(source) -> dict:
	get = source.get if hasattr(source, "get") else lambda k: getattr(source, k, None)
	return {k: (get(k) or "") for k in THEME_TOKENS}


def is_on(tokens: dict, key: str) -> bool:
	"""On/Off tokens (app settings): anything but "On" is off."""
	return str(tokens.get(key) or "").strip().lower() in ("on", "1", "yes", "true")


def lines_of(tokens: dict, key: str) -> list[str]:
	return [x.strip() for x in str(tokens.get(key) or "").replace(",", "\n").splitlines() if x.strip()]


def layout_exclude(tokens: dict) -> list[str]:
	"""The layout_exclude token (DocTypes that keep the stock Frappe look; one per line, or commas) as a
	list, in order, without repeats. Every other DocType gets the theme's form and list design."""
	raw = (tokens.get("layout_exclude") or "").replace(",", "\n")
	out = []
	for line in raw.splitlines():
		name = line.strip()
		if name and name not in out:
			out.append(name)
	return out


def theme_hash(tokens: dict, global_css) -> str:
	return _sha({"tokens": {k: (tokens.get(k) or "") for k in THEME_TOKENS}, "global_css": global_css or ""})


def theme_css(tokens: dict, global_css: str = "") -> str:
	"""The theme as CSS variables on :root, followed by the global CSS."""
	lines = []
	for key, var in THEME_CSS_VARS.items():
		val = (tokens.get(key) or "").strip()
		if val:
			lines.append(f"  {var}: {_css_safe(val)};")
	logo = (tokens.get("logo") or "").strip()
	if logo:
		lines.append(f"  --ui-logo: url(\"{_css_safe(logo).replace(chr(34), '')}\");")
	css = ":root {\n" + "\n".join(lines) + "\n}\n"
	return css + (global_css or "")


def _css_safe(v: str) -> str:
	# A token is a single value: no way to close the rule or open a new one.
	return "".join(ch for ch in v if ch not in "{};<>\\")


def desk_css(tokens: dict) -> str:
	"""The site theme for all of Frappe Desk (light mode): Frappe's own colour, font and radius variables
	are pointed at the theme, so lists, forms, reports, workspaces, sidebars and dialogs follow it, and a few
	selectors add the concept details (white shell, soft tints of the theme colour, cards, pills).
	Shades are derived from the primary colour with color-mix(), so any colour works."""
	t = {k: _css_safe((tokens.get(k) or "").strip()) for k in THEME_TOKENS}
	root = [":root {"] + [f"  {var}: {t[key]};" for key, var in THEME_CSS_VARS.items() if t.get(key)] + ["}"]
	css = "\n".join(root) + "\n"
	p, surface, text = t["primary_color"], t["surface_color"], t["text_color"]
	LIGHT, DARK, ANY = 'html[data-theme="light"]', 'html[data-theme="dark"]', "html[data-theme]"

	def block(sel, decls):
		return (sel + " {\n" + "".join(f"  {d};\n" for d in decls) + "}\n") if decls else ""

	common_v, light_v, dark_v = [], [], []
	if p:
		common_v += [f"--primary: {p}", f"--primary-color: {p}", f"--btn-primary: {p}", f"--border-primary: {p}",
			"--navbar-bg: #ffffff", "--focus-ring: 0 0 0 2px var(--bfx-tint-4)"]
		for target, base, accent, line, strong in ((light_v, "#ffffff", f"color-mix(in srgb, {p} 82%, #000000)", "#e1e8e7", "#cfd9d8"),
				(dark_v, "#171717", f"color-mix(in srgb, {p} 55%, #ffffff)", "#2e2e2e", "#3d3d3d")):
			mix = lambda pct, b=base: f"color-mix(in srgb, {p} {pct}%, {b})"
			target += [f"--bfx-line: {line}", f"--bfx-line-strong: {strong}",
				f"--bfx-accent-text: {accent}", f"--bfx-primary-dark: color-mix(in srgb, {p} 82%, #000000)",
				f"--bfx-tint-1: {mix(4)}", f"--bfx-tint-2: {mix(8)}", f"--bfx-tint-3: {mix(15)}", f"--bfx-tint-4: {mix(28)}",
				f"--sidebar-select-color: {mix(15)}", f"--highlight-color: {mix(6)}", f"--subtle-accent: {mix(4)}",
				f"--subtle-fg: {mix(8)}", f"--fg-hover-color: {mix(8)}"]
		light_v += ["--control-bg: #ffffff", f"--surface-sidebar: color-mix(in srgb, {p} 3%, #ffffff)", f"--desk-sidebar-bg: color-mix(in srgb, {p} 3%, #ffffff)"]
	if surface:
		light_v += [f"--bg-color: {surface}", "--fg-color: #ffffff", "--card-bg: #ffffff", "--modal-bg: #ffffff",
			"--popover-bg: #ffffff"]
	if text:
		light_v += [f"--text-color: {text}", f"--heading-color: {text}"]
	if t["font_family"]:
		common_v.append(f"--font-stack: {t['font_family']}")
	if t["radius"]:
		r = t["radius"]
		common_v += [f"--border-radius: {r}", f"--border-radius-md: {r}", f"--radius: {r}", f"--radius-md: {r}",
			f"--border-radius-lg: calc({r} * 1.5)", f"--radius-lg: calc({r} * 1.5)"]
	# html[data-theme] also matches "automatic" before desk.js resolves it, so the theme shows in every mode.
	css += block(ANY, common_v) + block(LIGHT, light_v) + block(DARK, dark_v)
	if t["font_family"]:
		css += f"{ANY} body {{ font-family: var(--font-stack); }}\n"
	if p:
		css += DESK_RULES.replace("HTML", ANY) + PILL_RULES.replace("HTML", LIGHT) + LAYOUT_RULES.replace("HTML", LIGHT + " body.bfx-layout")
	return css


# Component rules for Frappe Desk; "HTML" is replaced with the light-theme selector.
DESK_RULES = """
/* Top bar */
HTML .navbar { background: #fff; border-bottom: 1px solid var(--bfx-line); }
HTML .navbar .search-bar .form-control { background: #f5f7f6; border-radius: 10px; }

/* Buttons, links, focus, checkboxes, progress */
HTML .btn-primary, HTML .btn-primary:focus { background-color: var(--primary); border-color: var(--primary); color: #fff; }
HTML .btn-primary:hover, HTML .btn-primary:active { background-color: var(--bfx-accent-text); border-color: var(--bfx-accent-text); color: #fff; }
HTML .form-control:focus, HTML .input-with-feedback:focus, HTML select:focus { border-color: var(--primary); box-shadow: var(--focus-ring); }
HTML input[type="checkbox"]:checked { background-color: var(--primary); border-color: var(--primary); }
HTML .progress-bar { background-color: var(--primary); }
HTML .page-container a.text-primary, HTML .ql-editor a, HTML .like-disabled-input a, HTML .control-value a { color: var(--primary); }

/* Sidebars: active item in the theme colour */
HTML .standard-sidebar-item.selected, HTML .desk-sidebar .standard-sidebar-item.selected { background: var(--bfx-tint-3); }
HTML .standard-sidebar-item.selected .sidebar-item-label, HTML .standard-sidebar-item.selected .item-anchor,
HTML .active-sidebar, HTML .active-sidebar .sidebar-item-label { color: var(--bfx-accent-text); font-weight: 600; }
HTML .standard-sidebar-item.selected svg.icon, HTML .active-sidebar svg.icon { stroke: var(--bfx-accent-text); }

/* List views */
HTML .frappe-list .list-row-head, HTML .list-row-head { background: var(--bfx-tint-2); }
HTML .list-row-head .list-row-col, HTML .list-row-head .list-subject { color: var(--text-muted); font-weight: 600; }
HTML .list-row:hover, HTML .list-row-container:hover .list-row { background: var(--bfx-tint-1); }
HTML .list-row .level-item.bold a, HTML .list-subject a.ellipsis:hover { color: var(--bfx-accent-text); }
HTML .frappe-card, HTML .layout-main-section.frappe-card { border-radius: var(--border-radius-lg); }

/* Forms: tabs, section heads, active tab underline */
HTML .form-tabs-list .nav-link.active, HTML .form-tabs .nav-link.active, HTML .nav-tabs .nav-link.active {
  color: var(--bfx-accent-text); border-bottom: 2px solid var(--primary); font-weight: 600; }
HTML .form-section .section-head, HTML .form-section .section-head.collapsible { color: var(--bfx-accent-text); }
HTML .form-dashboard-section .form-link-title { color: var(--text-muted); }

/* Reports and data tables */
HTML .dt-cell--header .dt-cell__content, HTML .dt-cell--header { background-color: var(--bfx-tint-2); font-weight: 600; }
HTML .dt-row:hover .dt-cell, HTML .dt-row--highlight .dt-cell { background-color: var(--bfx-tint-1); }
HTML .dt-cell--focus .dt-cell__content { outline: 2px solid var(--primary); }
HTML .report-wrapper .table thead th, HTML .table thead th { background: var(--bfx-tint-2); }

/* Workspaces */
HTML .widget.shortcut-widget-box:hover, HTML .widget.links-widget-box:hover, HTML .widget.number-widget-box:hover { border-color: var(--primary); }
HTML .widget .widget-head .widget-title, HTML .workspace-title { color: var(--text-color); }
HTML .links-widget-box .link-item:hover { background: var(--bfx-tint-1); }

/* Dialogs and dropdowns */
HTML .modal-content { border-radius: calc(var(--border-radius-lg) * 1.5); border: 1px solid var(--bfx-line); }
HTML .dropdown-item.active, HTML .dropdown-item:active { background: var(--bfx-tint-3); color: var(--bfx-accent-text); }
/* Link lists. Frappe gives the list z-index 4, the same as the sticky Save bar, which comes later in the page and
   so paints over it: the list goes above the bar and floating buttons (1030), below dialogs (1050), solid, and opens
   upwards (.bfx-ac-up, from bfx_desk.js) when there is no room below. Frappe v16 rows are <div role="option">. */
HTML .awesomplete > ul { z-index: 1040 !important; background: var(--popover-bg, var(--fg-color)) !important; backdrop-filter: none;
  max-height: 320px; overflow-y: auto; overscroll-behavior: contain; }
HTML .modal .awesomplete > ul { z-index: 1060 !important; }
HTML .awesomplete > ul.bfx-ac-up { top: auto !important; bottom: calc(100% + 4px) !important; margin-top: 0 !important; }
HTML .awesomplete > ul > :is(li, [role="option"]) { border-radius: 8px; }
HTML .awesomplete > ul > :is(li, [role="option"])[aria-selected="true"] { background: var(--bfx-tint-3) !important;
  color: var(--bfx-accent-text) !important; box-shadow: inset 3px 0 0 var(--primary); }
HTML .awesomplete > ul > [aria-disabled="true"] { cursor: default; }
HTML :is(select.form-control, .awesomplete input):focus-visible { outline: 2px solid var(--primary); outline-offset: 1px; }

/* Frappe v16 shell, as in the concepts: a white rail and top bar, the active item on a soft tint of the theme colour */
HTML .dock { background: #fff; border-right: 1px solid var(--bfx-line); --dock-ink: var(--text-muted); --dock-ink-hover: var(--bfx-accent-text);
  --dock-ink-active: var(--bfx-accent-text); }
HTML .dock .dock-logo, HTML .dock .dock-utilities:not(:empty) { border-bottom-color: var(--bfx-line); }
HTML .dock .dock-item, HTML .dock .dock-utilities .dock-item { color: var(--dock-ink); border-radius: 10px; }
HTML .dock .dock-item:hover, HTML .dock .dock-utilities .dock-item:hover { background: var(--bfx-tint-2); color: var(--bfx-accent-text); }
HTML .dock .dock-item.active { background: var(--bfx-tint-3); color: var(--bfx-accent-text); }
HTML .desktop-navbar { background: #fff; color: var(--text-color); border-bottom: 1px solid var(--bfx-line); }
HTML .desktop-navbar input, HTML .desktop-navbar .search-bar, HTML .desktop-navbar [class*="search"] { color: var(--text-color); }

/* An empty side column (a list with nothing in its sidebar) takes no room, so the page sits next to the menu */
HTML .layout-side-section:not(:has(.sidebar-section, .form-sidebar, .sidebar-menu > li, .list-sidebar > *, .sidebar-label, .print-preview-sidebar > *)) {
  display: none !important; }
HTML .layout-main:has(> .layout-side-section:not(:has(.sidebar-section, .form-sidebar, .sidebar-menu > li, .list-sidebar > *, .sidebar-label, .print-preview-sidebar > *)))
  > .layout-main-section-wrapper { flex: 1 1 100%; width: 100%; max-width: 100%; }

/* Frappe v16 page head: white, with a large dark title */
HTML .page-head { background: var(--fg-color, #fff); border-bottom: 1px solid var(--bfx-line); }
HTML .page-head .page-title .title-text, HTML .page-head .page-title { color: var(--text-color); font-weight: 700; font-size: 20px; }

/* Frappe v16 buttons (es-button): solid buttons such as "Add User" or "Save" in the theme colour */
HTML .es-button:not([data-theme]):not(.btn-danger) { --bt-solid-bg: var(--primary); --bt-solid-bg-hover: var(--bfx-primary-dark);
  --bt-solid-bg-active: var(--bfx-primary-dark); --bt-solid-fg: #fff; }
HTML .es-button.primary-action { background: var(--primary); color: #fff; }
HTML .es-button.primary-action:hover { background: var(--bfx-primary-dark); }

/* DocType forms (entry and edit pages), as in the mockups: the page is the light surface and every
   section, the tab bar, the side panel and the comments sit on it as white rounded cards. */
HTML .std-form-layout > .form-layout > .form-page, HTML .form-layout > .form-page { background-color: transparent; box-shadow: none; }
HTML .form-layout .form-section.card-section.visible-section { background: var(--fg-color); border: 1px solid var(--bfx-line);
  border-radius: calc(var(--border-radius-lg) * 1.5); margin: 14px 0; padding: 6px 22px 14px; box-shadow: 0 1px 2px rgba(16,24,40,.04); }
HTML .form-layout .form-section .section-head { font-size: 11.5px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase;
  color: #64748b; display: flex; align-items: center; gap: 8px; padding: 16px 0 6px; margin-bottom: 4px; border-bottom: 0; }
HTML .form-layout .form-section .section-head .collapse-indicator { margin-left: 2px; }
HTML .form-layout .form-section .section-head.collapsed { border-bottom-color: transparent; margin-bottom: 0; }
HTML .form-tabs-list { border: 1px solid var(--bfx-line); border-radius: var(--border-radius-lg); margin-top: 12px; padding: 0 12px; }
HTML .form-tabs-list .form-tabs .nav-link { color: var(--text-muted); }
HTML .form-tabs-list .form-tabs .nav-link.active, HTML .form-tabs .nav-item .nav-link.active {
  color: var(--bfx-accent-text) !important; border-bottom: 2px solid var(--primary) !important; font-weight: 600; }
HTML .frappe-control .control-label, HTML .frappe-control .label-area { color: var(--text-color); font-weight: 500; }
HTML .frappe-control .control-label.reqd::after { color: #c0392b; }
HTML .form-layout .frappe-control .form-control, HTML .form-layout .frappe-control .awesomplete input,
HTML .form-layout .frappe-control select.form-control { border: 1px solid var(--bfx-line-strong); border-radius: 10px; min-height: 38px; }
HTML .form-layout .frappe-control .form-control:hover { border-color: var(--bfx-tint-4); }
HTML .form-layout .frappe-control .form-control:focus { border-color: var(--primary); box-shadow: var(--focus-ring); }
HTML .form-layout .frappe-control .like-disabled-input, HTML .form-layout .frappe-control .control-value.like-disabled-input {
  border: 1px dashed var(--bfx-line-strong); }
HTML .form-layout .frappe-control.has-error .form-control { border-color: #d64545; }
HTML .form-sidebar.overlay-sidebar, HTML .layout-side-section .form-sidebar { background: var(--fg-color); border: 1px solid var(--bfx-line);
  border-radius: var(--border-radius-lg); padding: 14px; margin-top: 12px; }
HTML .form-footer { background: var(--fg-color); border: 1px solid var(--bfx-line); border-radius: var(--border-radius-lg);
  margin: 12px 0 24px; padding: 8px 20px 18px; }
HTML .form-footer .timeline-item.activity-title, HTML .form-footer .new-timeline .timeline-item { background: transparent; }
HTML .form-footer .comment-input-header, HTML .form-footer .timeline-label { color: var(--bfx-accent-text); }
HTML .form-message { border-radius: var(--border-radius-lg); }

/* Frappe v16 sidebar: active item tinted, with a theme bar on its left */
HTML .body-sidebar .standard-sidebar-item.active-sidebar, HTML .active-sidebar { background: var(--bfx-tint-3); box-shadow: inset 3px 0 0 var(--primary); }
HTML .body-sidebar .standard-sidebar-item.active-sidebar .item-anchor { color: var(--bfx-accent-text); font-weight: 600; }

"""

# Status pills in the mockup colours, light mode only.
PILL_RULES = """
/* Status pills in the mockup colours (word plus colour) */
HTML .indicator-pill.blue, HTML .indicator-pill-right.blue { background: var(--bfx-tint-3); color: var(--bfx-accent-text); }
HTML .indicator-pill.orange, HTML .indicator-pill.yellow { background: #fff4dd; color: #8a5300; }
HTML .indicator-pill.red { background: #fde4e4; color: #a3102f; }
HTML .indicator-pill.green { background: #e3f4ec; color: #0a6b4d; }
/* Frappe v16 badges (es-badge) */
HTML .es-badge[data-theme=blue], HTML .es-badge[data-theme=cyan], HTML .es-badge[data-theme=light-blue] {
  --c-fill: var(--bfx-tint-3); --c-fg: var(--bfx-accent-text); --c-solid-bg: var(--primary); }
HTML .es-badge[data-theme=orange], HTML .es-badge[data-theme=yellow], HTML .es-badge[data-theme=amber] { --c-fill: #fff4dd; --c-fg: #8a5300; }
HTML .es-badge[data-theme=red] { --c-fill: #fde4e4; --c-fg: #a3102f; }
HTML .es-badge[data-theme=green] { --c-fill: #e3f4ec; --c-fg: #0a6b4d; }
/* Drafts read as "waiting" (amber), as in the mock-ups, not as an error (Frappe paints them red) */
HTML .es-badge[data-filter="docstatus,=,0"], HTML .indicator-pill[data-filter="docstatus,=,0"] { --c-fill: #fff4dd; --c-fg: #8a5300; }
"""


# The concept look (white shell, mint tints, KPI cards with trend lines, filter pills) for every DocType: the Desk script puts body.bfx-layout on every Desk page except the
# list, report and form of DocTypes listed in the layout_exclude token (frappe.boot.bfx_layout.exclude).
LAYOUT_RULES = """
/* Sidebar: white, items in muted ink, the active item on a soft tint of the theme colour */
HTML .body-sidebar { background: #fff; border-right: 1px solid var(--bfx-line); --sidebar-select-color: transparent; }
HTML .body-sidebar .item-anchor, HTML .body-sidebar .sidebar-item-label, HTML .body-sidebar .standard-sidebar-item { color: #3b4754; }
HTML .body-sidebar svg.icon, HTML .body-sidebar .icon { stroke: #5b6773; --icon-stroke: #5b6773; }
HTML .body-sidebar .standard-sidebar-item { border-radius: 10px; }
HTML .body-sidebar .standard-sidebar-item:not(.active-sidebar):has(a:not(.section-break)):hover { background: var(--bfx-tint-1); }
HTML .body-sidebar .standard-sidebar-item.active-sidebar, HTML .body-sidebar .active-sidebar { background: var(--bfx-tint-3); box-shadow: none; }
HTML .body-sidebar .standard-sidebar-item.active-sidebar .item-anchor, HTML .body-sidebar .active-sidebar .sidebar-item-label {
  color: var(--bfx-accent-text); font-weight: 600; }
HTML .body-sidebar .standard-sidebar-item.active-sidebar svg.icon { stroke: var(--bfx-accent-text); }

/* KPI cards above the list: tinted round icon, big number, trend against last week, and a small trend line */
HTML .bfx-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 14px; margin: 14px 0; }
HTML .bfx-kpi { position: relative; display: flex; align-items: flex-start; gap: 14px; background: #fff; border: 1px solid var(--bfx-line);
  border-radius: calc(var(--border-radius-lg) * 1.5); padding: 16px 18px 40px; box-shadow: 0 1px 2px rgba(16,24,40,.04); overflow: hidden; }
HTML .bfx-kpi-icon { width: 44px; height: 44px; border-radius: 50%; display: grid; place-items: center; flex: none;
  background: var(--bfx-tint-2); color: var(--bfx-accent-text); }
HTML .bfx-kpi-bad .bfx-kpi-icon { background: #fdecec; color: #b42318; }
HTML .bfx-kpi-wait .bfx-kpi-icon { background: #fff4e0; color: #b45309; }
HTML .bfx-kpi-text { display: grid; gap: 3px; min-width: 0; position: relative; z-index: 1; }
HTML .bfx-kpi-label { font-size: 13px; color: #3b4754; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
HTML .bfx-kpi-value { font-size: 26px; line-height: 1.15; font-weight: 700; color: var(--text-color); }
HTML .bfx-kpi-trend { font-size: 12px; color: var(--text-muted); }
HTML .bfx-kpi-trend b { color: var(--bfx-accent-text); font-weight: 600; }
HTML .bfx-kpi-trend b.down { color: #b42318; }
HTML .bfx-spark { position: absolute; left: 0; right: 0; bottom: 0; width: 100%; height: 44px; color: var(--primary); }

/* Filter pills above the table: one per status, with its count */
HTML .bfx-list-bar, HTML .bfx-pills { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 4px 0 12px; }
HTML .bfx-list-bar button { border: 1px solid var(--bfx-line-strong); background: #fff; color: #3b4754; border-radius: 999px;
  padding: 6px 16px; font-size: 13px; line-height: 1.2; }
HTML .bfx-list-bar button:hover { border-color: var(--primary); color: var(--bfx-accent-text); }
HTML .bfx-list-bar button.on { background: var(--bfx-primary-dark); border-color: var(--bfx-primary-dark); color: #fff; font-weight: 600; }
HTML .bfx-list-bar .bfx-list-report { margin-left: auto; font-size: 12px; color: var(--bfx-accent-text); }

/* The list as a white rounded card: light header row, plain rows with fine lines, status pills */
HTML .frappe-list { background: #fff; border: 1px solid var(--bfx-line); border-radius: calc(var(--border-radius-lg) * 1.5); overflow: hidden;
  box-shadow: 0 1px 2px rgba(16,24,40,.04); }
HTML .frappe-list .list-row-head { background: #f5f7f6; border-bottom: 1px solid var(--bfx-line); }
HTML .frappe-list .list-row-head .list-row-col, HTML .frappe-list .list-row-head .list-subject, HTML .frappe-list .list-row-head span {
  font-size: 13px; font-weight: 600; color: #2f3b46; }
HTML .frappe-list .result .list-row-container .list-row:hover { background: var(--bfx-tint-1); }
HTML .frappe-list .list-row { border-bottom: 1px solid var(--bfx-line); min-height: 48px; }
HTML .frappe-list .list-subject a, HTML .frappe-list .list-subject .bold a { color: var(--text-color); font-weight: 600; }
HTML .frappe-list .list-subject a:hover { color: var(--bfx-accent-text); }
HTML .frappe-list .es-badge, HTML .frappe-list .indicator-pill { border-radius: 999px; font-weight: 500; }
HTML .frappe-list .list-paging-area { background: #fff; }
HTML .frappe-list .progress { height: 6px; border-radius: 999px; background: var(--bfx-line); }
/* Forms of chosen DocTypes, drawn in place at their own address */
HTML .bfx-form-head { background: #fff; border: 1px solid var(--bfx-line); border-radius: calc(var(--border-radius-lg) * 1.5); padding: 18px 22px;
  margin-top: 12px; display: grid; gap: 10px; box-shadow: 0 1px 2px rgba(16,24,40,.04); }
HTML .bfx-form-title { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
HTML .bfx-form-title h3 { margin: 0; font-size: 22px; font-weight: 700; color: var(--text-color); }
HTML .bfx-form-name { font-weight: 400; font-size: 13px; color: var(--text-muted); }
HTML .bfx-dirty { font-size: 12px; color: #8a5300; }
HTML .bfx-form-meta { font-size: 12px; color: var(--text-muted); }
HTML .bfx-steps { display: flex; gap: 4px; }
HTML .bfx-steps > i { flex: 1; height: 5px; border-radius: 3px; background: var(--bfx-line); }
HTML .bfx-steps > i.done { background: var(--primary); }
HTML .bfx-steps > i.now { background: var(--ui-secondary, #e8a33d); }
HTML .bfx-pill { display: inline-block; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 600; white-space: nowrap; }
HTML .bfx-pill-good { background: #e3f4ec; color: #0a6b4d; }
HTML .bfx-pill::before { content: ""; display: inline-block; width: 6px; height: 6px; border-radius: 50%; background: currentColor; margin-right: 6px; vertical-align: 1px; }
HTML .bfx-pill-wait { background: #fff4dd; color: #8a5300; }
HTML .bfx-pill-bad { background: #fde4e4; color: #a3102f; }
HTML .bfx-form-actions { position: sticky; bottom: 0; z-index: 4; display: flex; align-items: center; gap: 8px; margin: 12px 0 0;
  padding: 10px 16px; background: #fff; border: 1px solid var(--bfx-line); border-radius: var(--border-radius-lg);
  box-shadow: 0 -4px 12px rgba(16,24,40,.06); }
HTML .bfx-form-actions[hidden] { display: none; }
HTML .bfx-spacer { flex: 1; }
HTML .bfx-actions-note { font-size: 12px; color: var(--text-muted); }
HTML .bfx-btn-danger { color: #b42318; border-color: #f1b5b5; }
HTML .bfx-recent { background: #fff; border: 1px solid var(--bfx-line); border-radius: var(--border-radius-lg); overflow: hidden; margin-bottom: 14px; }
HTML .bfx-recent-bar { padding: 12px 14px; color: var(--text-color); font-size: 14px; font-weight: 700; border-bottom: 1px solid var(--bfx-line); }
HTML .bfx-recent ul { list-style: none; margin: 0; padding: 0; }
HTML .bfx-recent li { display: flex; align-items: center; gap: 6px; padding: 8px 12px; border-top: 1px solid var(--bfx-line); }
HTML .bfx-recent li.on { background: var(--bfx-tint-3); box-shadow: inset 3px 0 0 var(--primary); }
HTML .bfx-recent li a { flex: 1; min-width: 0; display: grid; color: var(--text-color); text-decoration: none; }
HTML .bfx-recent li b { font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-color); }
HTML .bfx-recent li span { font-size: 11px; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
HTML .bfx-recent li .bfx-pill { font-size: 10px; padding: 1px 7px; color: inherit; }
HTML .bfx-recent li .bfx-pill-good { color: #0a6b4d; } HTML .bfx-recent li .bfx-pill-wait { color: #8a5300; } HTML .bfx-recent li .bfx-pill-bad { color: #a3102f; }
HTML .bfx-recent-empty { padding: 10px 12px; margin: 0; font-size: 12px; color: var(--text-muted); }
/* A one-column section (a DocType with no Column Breaks) becomes a two-column grid; wide fields span both */
HTML .form-layout .form-section :is(.section-body, .section-head) { max-width: none; width: auto; margin-left: 0; margin-right: 0; }
HTML .form-layout .form-column.col-sm-12 > form { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 0 24px; }
HTML .form-layout .form-column .frappe-control.input-max-width { max-width: none; }
HTML .form-layout .form-column.col-sm-12 > form > .frappe-control:is([data-fieldtype="Table"], [data-fieldtype="Small Text"],
  [data-fieldtype="Text"], [data-fieldtype="Long Text"], [data-fieldtype="Text Editor"], [data-fieldtype="Markdown Editor"],
  [data-fieldtype="Code"], [data-fieldtype="HTML Editor"], [data-fieldtype="HTML"], [data-fieldtype="Table MultiSelect"],
  [data-fieldtype="Heading"], [data-fieldtype="Attach Image"]) { grid-column: 1 / -1; }
HTML .form-layout .form-grid .grid-heading-row { background: #f2f5f7; }
HTML .form-layout .form-grid .grid-heading-row .static-area { font-size: 13px; font-weight: 600; color: #2f3b46; }
/* Record header, route, attachments and confirm sheet, as in the Sommoti request-detail mock-up */
HTML .bfx-form-top { display: flex; align-items: center; gap: 10px; justify-content: space-between; }
HTML .bfx-form-tag { font-size: 11px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: var(--bfx-accent-text); }
HTML .bfx-form-h { margin: 0; font-size: 22px; font-weight: 700; color: var(--text-color); }
HTML .bfx-label { font-size: 11px; font-weight: 700; letter-spacing: .07em; text-transform: uppercase; color: #64748b; margin-bottom: 10px; }
HTML .bfx-route, HTML .bfx-attach { background: #fff; border: 1px solid var(--bfx-line); border-radius: calc(var(--border-radius-lg) * 1.5);
  padding: 16px 22px; margin-top: 14px; }
HTML .bfx-route[hidden], HTML .bfx-attach[hidden] { display: none; }
HTML .bfx-route ol { list-style: none; margin: 0; padding: 0; }
HTML .bfx-route li { position: relative; padding: 0 0 14px 26px; font-size: 14px; color: var(--text-color); }
HTML .bfx-route li:last-child { padding-bottom: 0; }
HTML .bfx-route li::before { content: ""; position: absolute; left: 2px; top: 4px; width: 12px; height: 12px; border-radius: 50%; background: var(--primary); }
HTML .bfx-route li:not(:last-child)::after { content: ""; position: absolute; left: 7px; top: 18px; bottom: 2px; width: 2px; background: var(--bfx-line); }
HTML .bfx-route li.bad::before { background: #d92d20; }
HTML .bfx-route li.wait::before { background: #fff; border: 2.5px solid var(--ui-secondary, #f59f0b); width: 13px; height: 13px; left: 1.5px; }
HTML .bfx-route li b { font-weight: 700; }
HTML .bfx-route li span { display: block; font-size: 12.5px; color: var(--text-muted); margin-top: 2px; }
HTML .bfx-chips { display: flex; flex-wrap: wrap; gap: 8px; }
HTML .bfx-chip { background: #eef2f6; color: #334155; border-radius: 999px; padding: 4px 12px; font-size: 13px; text-decoration: none; }
HTML .bfx-chip:hover { background: var(--bfx-tint-3); color: var(--bfx-accent-text); text-decoration: none; }
HTML .bfx-form-actions .btn { min-width: 110px; height: 40px; border-radius: 10px; font-weight: 600; }
HTML .bfx-btn-danger { color: #b42318; background: #fff; border: 1px solid #f1b5b5; }
HTML .bfx-btn-danger:hover { background: #fef3f2; color: #b42318; }
HTML .bfx-btn-danger-solid { background: #b42318; color: #fff; border-color: #b42318; }
HTML .bfx-sheet-wrap { position: fixed; inset: 0; z-index: 1100; background: rgba(15,23,42,.45); display: flex; align-items: flex-end; justify-content: center; }
HTML .bfx-sheet { width: min(480px, 100%); background: #fff; border-radius: 22px 22px 0 0; padding: 26px 22px 22px; text-align: center;
  display: grid; gap: 10px; box-shadow: 0 -10px 30px rgba(15,23,42,.18); animation: bfx-up .18s ease-out; }
HTML .bfx-sheet h4 { margin: 0; font-size: 20px; font-weight: 700; }
HTML .bfx-sheet p { margin: 0 0 8px; color: var(--text-muted); }
HTML .bfx-sheet .btn { height: 46px; border-radius: 12px; font-weight: 600; font-size: 15px; }
@keyframes bfx-up { from { transform: translateY(40px); opacity: .4; } to { transform: none; opacity: 1; } }

/* A record that can't be changed any more: flat sections, small uppercase labels, label / value rows, ticked checks */
HTML.bfx-view .form-layout .frappe-control:not([data-fieldtype="Table"]):not([data-fieldtype="Check"]) .form-group {
  display: grid; grid-template-columns: minmax(120px, 38%) 1fr; gap: 12px; align-items: baseline; margin-bottom: 6px; }
HTML.bfx-view .form-layout .frappe-control .clearfix { margin: 0; }
HTML.bfx-view .form-layout .frappe-control .control-label { color: #64748b; font-weight: 400; margin: 0; }
HTML.bfx-view .form-layout .frappe-control .control-value, HTML.bfx-view .form-layout .frappe-control .like-disabled-input {
  border: 0; background: transparent; padding: 0; min-height: 0; color: var(--text-color); font-weight: 500; }
HTML.bfx-view .form-layout .frappe-control .help-box { display: none; }
HTML.bfx-view .form-layout .frappe-control[data-fieldtype="Check"] .checkbox label { display: flex; gap: 8px; align-items: center; }
HTML.bfx-view .form-layout .frappe-control[data-fieldtype="Check"] input[type="checkbox"]:checked { background: transparent; border: 0; }
HTML.bfx-view .form-layout .frappe-control[data-fieldtype="Check"] input[type="checkbox"]:checked::after { content: "\2713"; color: #12805c; font-weight: 700; }

/* Install and notification prompts for the phone app */
HTML .bfx-pwa { position: fixed; left: 50%; transform: translateX(-50%); bottom: 18px; z-index: 1040; width: min(520px, calc(100% - 24px));
  display: flex; align-items: center; gap: 10px; background: #fff; border: 1px solid var(--bfx-line); border-radius: 14px;
  padding: 10px 10px 10px 16px; box-shadow: 0 10px 30px rgba(15,23,42,.16); font-size: 13.5px; }
HTML .bfx-pwa span { flex: 1; }
HTML .bfx-pwa .btn { border-radius: 10px; }
HTML .bfx-pwa-x { background: transparent; font-size: 20px; line-height: 1; color: var(--text-muted); }
HTML.bfx-has-bar .bfx-pwa { bottom: 92px; }
/* Frappe's back-to-top button sits above the action bar, not on its buttons */
HTML.bfx-has-bar .scroll-to-top { bottom: 86px !important; }
HTML .bfx-mfa { text-align: center; } HTML .bfx-mfa ol { text-align: left; padding-left: 18px; color: var(--text-muted); }
HTML .bfx-mfa img { width: 200px; height: 200px; margin: 6px auto 10px; display: block; border-radius: 12px; }
HTML .bfx-mfa-key code { font-size: 13px; letter-spacing: .04em; }

/* "App" desk style (UI Theme): on computers too, the phone look. A theme-colour page bar; a record reads as one
   centred white sheet with a compact header, flat sections under small labels, the route and a pinned action bar. */
@media (min-width: 768px) {
  HTML.bfx-app .page-head { background: var(--primary); border-bottom: 0; }
  HTML.bfx-app .page-head .page-title, HTML.bfx-app .page-head .page-title .title-text, HTML.bfx-app .page-head .page-title * { color: #fff; }
  HTML.bfx-app .page-head .indicator-pill, HTML.bfx-app .page-head .es-badge { background: rgba(255,255,255,.18); color: #fff; --c-fill: rgba(255,255,255,.18); --c-fg: #fff; }
  HTML.bfx-app .page-head svg.icon { stroke: #fff; }
  HTML.bfx-app .page-head .es-button:not(.primary-action), HTML.bfx-app .page-head .btn-default {
    background: rgba(255,255,255,.16); color: #fff; border-color: transparent; }
  HTML.bfx-app .page-head .es-button:not(.primary-action) svg, HTML.bfx-app .page-head .btn-default svg { stroke: #fff; color: #fff; }
  HTML.bfx-app .page-head .es-button.primary-action, HTML.bfx-app .page-head .btn-primary { background: #fff; color: var(--bfx-accent-text); }
  HTML.bfx-app .page-head .es-button.primary-action svg { stroke: var(--bfx-accent-text); }
  /* the record: one column of comfortable width, the side panel beside it */
  HTML.bfx-app.bfx-form .layout-main { justify-content: center; gap: 20px; }
  HTML.bfx-app.bfx-form .layout-main-section-wrapper { flex: 0 1 820px; max-width: 820px; width: auto; }
  HTML.bfx-app.bfx-form .layout-side-section { flex: 0 0 260px; }
  HTML.bfx-app .bfx-form-head { border-radius: 16px 16px 0 0; margin-bottom: 0; border-bottom: 1px solid var(--bfx-line); box-shadow: none; }
  HTML.bfx-app .form-tabs-list { border-radius: 0; margin: 0; border-top: 0; }
  HTML.bfx-app .form-layout .form-section.card-section.visible-section { border-radius: 0; margin: 0; border-top: 0; box-shadow: none; padding: 4px 24px 14px; }
  HTML.bfx-app .bfx-route, HTML.bfx-app .bfx-attach { border-radius: 0; margin: 0; border-top: 0; }
  HTML.bfx-app .bfx-form-actions { border-radius: 0 0 16px 16px; margin-top: 0; border-top: 1px solid var(--bfx-line); }
  HTML.bfx-app .bfx-form-actions .btn { min-width: 130px; height: 44px; }
  HTML.bfx-app .form-layout .form-message { margin: 0; border-radius: 0; }
  /* lists: a calm full-width table under the coloured bar */
  HTML.bfx-app .bfx-kpis { margin-top: 14px; }
}

/* Phones: a theme-colour header bar, one column, flat full-width cards and the action bar pinned to the bottom */
@media (max-width: 767.98px) {
  /* The menu slides in over the page; while it is closed its white panel must not cover the page */
  HTML.sidebar-collapsed .body-sidebar { background: transparent; border-right: 0; box-shadow: none; pointer-events: none; }
  HTML.sidebar-collapsed .body-sidebar > * { pointer-events: auto; }
  HTML .page-head { background: var(--primary); border-bottom: 0; }
  HTML .page-head .page-title, HTML .page-head .page-title .title-text, HTML .page-head .page-title * { color: #fff; }
  HTML .page-head .indicator-pill { background: rgba(255,255,255,.18); color: #fff; }
  HTML .page-head svg.icon { stroke: #fff; }
  HTML .page-head .es-button:not(.primary-action), HTML .page-head .btn-default { background: rgba(255,255,255,.16); color: #fff; border-color: transparent; }
  HTML .page-head .es-button.primary-action, HTML .page-head .btn-primary { background: #fff; color: var(--bfx-accent-text); }
  HTML .page-body.container { padding-left: 0; padding-right: 0; }
  HTML .bfx-form-head, HTML .bfx-route, HTML .bfx-attach, HTML .form-layout .form-section.card-section.visible-section, HTML .form-tabs-list,
  HTML .form-footer { border-radius: 0; border-left: 0; border-right: 0; margin: 0; box-shadow: none; }
  HTML .form-layout .form-section.card-section.visible-section { padding: 4px 16px 12px; }
  HTML .bfx-form-head, HTML .bfx-route, HTML .bfx-attach { padding: 14px 16px; }
  HTML .bfx-form-h { font-size: 19px; }
  HTML .form-layout .form-column.col-sm-12 > form { grid-template-columns: 1fr; }
  HTML.bfx-view .form-layout .frappe-control:not([data-fieldtype="Table"]):not([data-fieldtype="Check"]) .form-group { grid-template-columns: 42% 1fr; }
  HTML .bfx-form-actions { position: fixed; left: 0; right: 0; bottom: 0; z-index: 1030; margin: 0; border-radius: 0; border-width: 1px 0 0;
    padding: 12px 14px calc(12px + env(safe-area-inset-bottom)); gap: 10px; }
  HTML .bfx-form-actions .bfx-actions-note, HTML .bfx-form-actions .bfx-spacer { display: none; }
  HTML .bfx-form-actions .btn { flex: 1; min-width: 0; height: 46px; font-size: 15px; }
  HTML.bfx-has-bar .page-container, HTML.bfx-has-bar .layout-main-section { padding-bottom: 84px; }
  HTML .bfx-kpis { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; margin: 10px 12px; }
  HTML .bfx-kpi { padding: 12px 12px 34px; gap: 10px; }
  HTML .bfx-kpi-icon { width: 34px; height: 34px; }
  HTML .bfx-kpi-value { font-size: 20px; }
  HTML .bfx-list-bar { flex-wrap: nowrap; overflow-x: auto; margin: 0 12px 10px; padding-bottom: 4px; scrollbar-width: none; }
  HTML .bfx-list-bar button { flex: none; }
  HTML .frappe-list { border-radius: 0; border-left: 0; border-right: 0; }
  /* Rows fit the screen: no sideways scroll that cuts off the status pill */
  HTML .frappe-list .result-container .result, HTML .layout-main-section-wrapper .frappe-list .result-container .result { display: block !important; min-width: 0 !important; width: 100% !important; }
  HTML .frappe-list .result .list-row-container, HTML .frappe-list .list-row-head { width: 100% !important; min-width: 0 !important; }
  HTML .frappe-list .list-row .level-left { flex: 1 1 auto; min-width: 0; }
  HTML .frappe-list .list-row .level-right { flex: none; }
  /* KPI cards: compact on phones */
  HTML .bfx-kpi-trend { font-size: 11px; }
  HTML .bfx-spark { height: 26px; }
  HTML .bfx-kpi { padding-bottom: 26px !important; }
  /* Prompts sit above Frappe's bottom tab bar */
  HTML.has-mobile-nav .bfx-pwa { bottom: calc(72px + env(safe-area-inset-bottom)); }
}
"""


def login_css(tokens: dict) -> str:
	"""Frappe's /login page in the concept look: on wide screens the left half is a panel in the theme colour
	(with the theme logo, if set) and the sign-in card sits on the right; inputs and the button follow the theme."""
	t = {k: _css_safe((tokens.get(k) or "").strip()) for k in THEME_TOKENS}
	p = t["primary_color"] or "#1d6b43"
	logo = t["logo"].replace('"', "")
	S = 'body[data-path="login"]'
	css = f"""{S} {{ --bfx-p: {p}; background: #f6f8f7; }}
{S} .page-card, {S} .login-content {{ background: #fff; border: 1px solid #e3e8e6; border-radius: 18px;
  box-shadow: 0 10px 30px rgba(16,24,40,.06); padding: 36px 32px; }}
{S} .page-card-head h4 {{ font-weight: 800; letter-spacing: -.01em; }}
{S} .form-control {{ height: 48px; border-radius: 12px; border: 1px solid #d5ddda; background: #fff; }}
{S} .form-control:focus {{ border-color: var(--bfx-p); box-shadow: 0 0 0 3px color-mix(in srgb, var(--bfx-p) 22%, transparent); }}
{S} .btn-primary, {S} .btn-login, {S} button[type="submit"] {{ background: var(--bfx-p); border-color: var(--bfx-p); color: #fff;
  height: 48px; border-radius: 12px; font-weight: 600; }}
{S} .btn-primary:hover, {S} .btn-login:hover {{ background: color-mix(in srgb, var(--bfx-p) 85%, #000); }}
{S} a {{ color: color-mix(in srgb, var(--bfx-p) 85%, #000); }}
{S} .social-logins .btn, {S} .login-with-email-link {{ border-radius: 12px; border: 1px solid #d5ddda; background: #fff; }}
@media (min-width: 992px) {{
  {S}::before {{ content: ""; position: fixed; inset: 0 50% 0 0; z-index: 0;
    background: radial-gradient(circle at 20% 15%, color-mix(in srgb, var(--bfx-p) 55%, #ffffff) 0, transparent 45%),
      linear-gradient(160deg, color-mix(in srgb, var(--bfx-p) 92%, #ffffff), color-mix(in srgb, var(--bfx-p) 70%, #000000)); }}
  {S}::after {{ content: ""; position: fixed; left: 6%; top: 8%; width: 30%; height: 70px; z-index: 1;
    background: {f'url("{logo}") left center / contain no-repeat' if logo else 'none'}; }}
  {S} .page-content-wrapper {{ position: relative; z-index: 2; margin-left: 50%; width: 50%; min-height: 100vh; display: grid; place-items: center; }}
  {S} .page-content-wrapper > main {{ max-width: 520px; }}
  {S} .navbar, {S} .web-footer, {S} footer {{ position: relative; z-index: 2; margin-left: 50%; width: 50%; background: transparent; }}
}}
"""
	return css
