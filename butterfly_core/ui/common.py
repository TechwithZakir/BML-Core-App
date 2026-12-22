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
THEME_TOKENS = ("primary_color", "secondary_color", "surface_color", "text_color", "font_family", "radius", "spacing", "logo", "layout_exclude")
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
	selectors add the mockup details (teal top bar, tinted table headers, active tab and menu item, pills).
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
			f"--navbar-bg: {p}", "--focus-ring: 0 0 0 2px var(--bfx-tint-4)"]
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
HTML .navbar { background: var(--primary); border-bottom-color: transparent; }
HTML .navbar .navbar-brand, HTML .navbar .nav-link, HTML .navbar .navbar-nav > li > a, HTML .navbar .btn-reset,
HTML .navbar .breadcrumb, HTML .navbar .breadcrumb a, HTML .navbar .breadcrumb-item + .breadcrumb-item::before { color: #fff; }
HTML .navbar svg.icon { stroke: #fff; }
HTML .navbar .search-bar .form-control { background: rgba(255,255,255,.95); color: var(--text-color); }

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
HTML .modal-content { border-radius: var(--border-radius-lg); border-top: 4px solid var(--primary); }
HTML .dropdown-item.active, HTML .dropdown-item:active { background: var(--bfx-tint-3); color: var(--bfx-accent-text); }
HTML .awesomplete > ul > li[aria-selected="true"] { background: var(--bfx-tint-3); }

/* Frappe v16 shell: the left dock rail and the app launcher's top bar take the teal bar of the mockup */
HTML .dock { background: var(--primary); --dock-ink: rgba(255,255,255,.82); --dock-ink-hover: #fff; --dock-ink-active: var(--primary); }
HTML .dock .dock-logo, HTML .dock .dock-utilities:not(:empty) { border-bottom-color: rgba(255,255,255,.22); }
HTML .dock .dock-item, HTML .dock .dock-utilities .dock-item { color: var(--dock-ink); }
HTML .dock .dock-item:hover, HTML .dock .dock-utilities .dock-item:hover { background: rgba(255,255,255,.16); color: #fff; }
HTML .dock .dock-item.active { background: #fff; color: var(--primary); }
HTML .desktop-navbar { background: var(--primary); color: #fff; }
HTML .desktop-navbar svg.icon { stroke: #fff; }
HTML .desktop-navbar input, HTML .desktop-navbar .search-bar, HTML .desktop-navbar [class*="search"] { color: var(--text-color); }

/* Frappe v16 page head: white bar with a theme underline and a theme-coloured title */
HTML .page-head { background: var(--fg-color, #fff); border-bottom: 2px solid var(--primary); }
HTML .page-head .page-title .title-text, HTML .page-head .page-title { color: var(--bfx-accent-text); font-weight: 600; }

/* Frappe v16 buttons (es-button): solid buttons such as "Add User" or "Save" in the theme colour */
HTML .es-button:not([data-theme]):not(.btn-danger) { --bt-solid-bg: var(--primary); --bt-solid-bg-hover: var(--bfx-primary-dark);
  --bt-solid-bg-active: var(--bfx-primary-dark); --bt-solid-fg: #fff; }
HTML .es-button.primary-action { background: var(--primary); color: #fff; }
HTML .es-button.primary-action:hover { background: var(--bfx-primary-dark); }

/* DocType forms (entry and edit pages), as in the mockups: the page is the light surface and every
   section, the tab bar, the side panel and the comments sit on it as white rounded cards. */
HTML .std-form-layout > .form-layout > .form-page, HTML .form-layout > .form-page { background-color: transparent; box-shadow: none; }
HTML .form-layout .form-section.card-section.visible-section { background: var(--fg-color); border: 1px solid var(--bfx-line);
  border-radius: var(--border-radius-lg); margin: 12px 0; padding: 6px 20px 10px; box-shadow: 0 1px 2px rgba(16,24,40,.04); }
HTML .form-layout .form-section .section-head { font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase;
  color: var(--bfx-accent-text); padding: 12px 0 10px; margin-bottom: 8px; border-bottom: 1px solid var(--bfx-line); }
HTML .form-layout .form-section .section-head.collapsed { border-bottom-color: transparent; margin-bottom: 0; }
HTML .form-tabs-list { border: 1px solid var(--bfx-line); border-radius: var(--border-radius-lg); margin-top: 12px; padding: 0 12px; }
HTML .form-tabs-list .form-tabs .nav-link { color: var(--text-muted); }
HTML .form-tabs-list .form-tabs .nav-link.active, HTML .form-tabs .nav-item .nav-link.active {
  color: var(--bfx-accent-text) !important; border-bottom: 2px solid var(--primary) !important; font-weight: 600; }
HTML .frappe-control .control-label, HTML .frappe-control .label-area { color: var(--text-color); font-weight: 500; }
HTML .frappe-control .control-label.reqd::after { color: #c0392b; }
HTML .form-layout .frappe-control .form-control, HTML .form-layout .frappe-control .awesomplete input,
HTML .form-layout .frappe-control select.form-control { border: 1px solid var(--bfx-line-strong); }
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
"""


# The dashboard look for every DocType: the Desk script puts body.bfx-layout on every Desk page except the
# list, report and form of DocTypes listed in the layout_exclude token (frappe.boot.bfx_layout.exclude).
LAYOUT_RULES = """
/* Sidebar: dark theme colour, active item in the secondary colour */
HTML .body-sidebar { background: color-mix(in srgb, var(--primary) 72%, #000000); --sidebar-select-color: transparent; }
HTML .body-sidebar .sidebar-header, HTML .body-sidebar .sidebar-header *, HTML .body-sidebar .item-anchor,
HTML .body-sidebar .sidebar-item-label, HTML .body-sidebar .standard-sidebar-item, HTML .body-sidebar .section-break,
HTML .body-sidebar .sidebar-footer, HTML .body-sidebar .sidebar-footer * { color: rgba(255,255,255,.86); }
HTML .body-sidebar svg.icon, HTML .body-sidebar .icon { stroke: rgba(255,255,255,.86); --icon-stroke: rgba(255,255,255,.86); }
HTML .body-sidebar .standard-sidebar-item:not(.active-sidebar):has(a:not(.section-break)):hover { background: rgba(255,255,255,.1); }
HTML .body-sidebar .standard-sidebar-item.active-sidebar, HTML .body-sidebar .active-sidebar { background: var(--ui-secondary, #e8a33d); box-shadow: none; }
HTML .body-sidebar .standard-sidebar-item.active-sidebar .item-anchor, HTML .body-sidebar .active-sidebar .sidebar-item-label { color: #fff; font-weight: 600; }
HTML .body-sidebar .standard-sidebar-item.active-sidebar svg.icon { stroke: #fff; }

/* KPI cards above the list */
HTML .bfx-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 14px; margin: 14px 0; }
HTML .bfx-kpi { display: flex; align-items: center; gap: 14px; background: #fff; border: 1px solid var(--bfx-line);
  border-radius: var(--border-radius-lg); padding: 16px 18px; box-shadow: 0 1px 2px rgba(16,24,40,.04); }
HTML .bfx-kpi-icon { width: 40px; height: 40px; border-radius: 10px; display: grid; place-items: center; flex: none; }
HTML .bfx-kpi-total .bfx-kpi-icon { background: #fff1e6; color: #d9661f; }
HTML .bfx-kpi-good .bfx-kpi-icon { background: #e3f4ec; color: #0a6b4d; }
HTML .bfx-kpi-wait .bfx-kpi-icon { background: var(--bfx-tint-3); color: var(--bfx-accent-text); }
HTML .bfx-kpi-bad .bfx-kpi-icon { background: #fde4e4; color: #a3102f; }
HTML .bfx-kpi-mine .bfx-kpi-icon { background: #eef0ff; color: #4a4fc4; }
HTML .bfx-kpi-text { display: grid; gap: 2px; min-width: 0; }
HTML .bfx-kpi-label { font-size: 13px; color: var(--text-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
HTML .bfx-kpi-value { font-size: 24px; line-height: 1.1; font-weight: 700; color: var(--text-color); }

/* The list as a white card with a dark title bar */
HTML .frappe-list { background: #fff; border: 1px solid var(--bfx-line); border-radius: var(--border-radius-lg); overflow: hidden;
  box-shadow: 0 1px 2px rgba(16,24,40,.04); }
HTML .bfx-list-bar { display: flex; align-items: center; gap: 12px; padding: 12px 16px; color: #fff; font-weight: 600;
  background: color-mix(in srgb, var(--primary) 72%, #000000); }
HTML .bfx-list-title { display: inline-flex; align-items: center; gap: 8px; }
HTML .bfx-list-count { font-weight: 400; opacity: .8; font-size: 12px; }
HTML .bfx-list-report { margin-left: auto; color: #fff; font-size: 12px; opacity: .9; }
HTML .bfx-list-report:hover { color: #fff; opacity: 1; text-decoration: none; }
HTML .frappe-list .list-row-head { background: #fff; border-bottom: 1px solid var(--bfx-line); }
HTML .frappe-list .list-row-head .list-row-col, HTML .frappe-list .list-row-head .list-subject, HTML .frappe-list .list-row-head span {
  font-size: 11px; font-weight: 600; letter-spacing: .06em; text-transform: uppercase; color: var(--text-muted); }
HTML .frappe-list .result .list-row-container:nth-child(even) .list-row { background: color-mix(in srgb, var(--primary) 3%, #ffffff); }
HTML .frappe-list .result .list-row-container .list-row:hover { background: var(--bfx-tint-2); }
HTML .frappe-list .list-row { border-bottom: 1px solid var(--bfx-line); }
HTML .frappe-list .list-subject a, HTML .frappe-list .list-subject .bold a { color: var(--bfx-accent-text); font-weight: 600; }
HTML .frappe-list .es-badge, HTML .frappe-list .indicator-pill { border-radius: 999px; font-weight: 600; }
HTML .frappe-list .list-paging-area { background: #fff; }
HTML .frappe-list .progress { height: 6px; border-radius: 999px; background: var(--bfx-line); }
/* Forms of chosen DocTypes, drawn in place at their own address */
HTML .bfx-form-head { background: #fff; border: 1px solid var(--bfx-line); border-radius: var(--border-radius-lg); padding: 16px 20px;
  margin-top: 12px; display: grid; gap: 10px; box-shadow: 0 1px 2px rgba(16,24,40,.04); }
HTML .bfx-form-title { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
HTML .bfx-form-title h3 { margin: 0; font-size: 18px; font-weight: 700; color: var(--text-color); }
HTML .bfx-form-name { font-weight: 400; font-size: 13px; color: var(--text-muted); }
HTML .bfx-dirty { font-size: 12px; color: #8a5300; }
HTML .bfx-form-meta { font-size: 12px; color: var(--text-muted); }
HTML .bfx-steps { display: flex; gap: 4px; }
HTML .bfx-steps > i { flex: 1; height: 5px; border-radius: 3px; background: var(--bfx-line); }
HTML .bfx-steps > i.done { background: var(--primary); }
HTML .bfx-steps > i.now { background: var(--ui-secondary, #e8a33d); }
HTML .bfx-pill { display: inline-block; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 600; white-space: nowrap; }
HTML .bfx-pill-good { background: #e3f4ec; color: #0a6b4d; }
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
HTML .bfx-recent-bar { padding: 9px 12px; color: #fff; font-size: 12px; font-weight: 600; background: color-mix(in srgb, var(--primary) 72%, #000000); }
HTML .bfx-recent ul { list-style: none; margin: 0; padding: 0; }
HTML .bfx-recent li { display: flex; align-items: center; gap: 6px; padding: 8px 12px; border-top: 1px solid var(--bfx-line); }
HTML .bfx-recent li:nth-child(even) { background: color-mix(in srgb, var(--primary) 3%, #ffffff); }
HTML .bfx-recent li.on { background: var(--bfx-tint-3); box-shadow: inset 3px 0 0 var(--primary); }
HTML .bfx-recent li a { flex: 1; min-width: 0; display: grid; color: var(--text-color); text-decoration: none; }
HTML .bfx-recent li b { font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--bfx-accent-text); }
HTML .bfx-recent li span { font-size: 11px; color: var(--text-muted); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
HTML .bfx-recent li .bfx-pill { font-size: 10px; padding: 1px 7px; color: inherit; }
HTML .bfx-recent li .bfx-pill-good { color: #0a6b4d; } HTML .bfx-recent li .bfx-pill-wait { color: #8a5300; } HTML .bfx-recent li .bfx-pill-bad { color: #a3102f; }
HTML .bfx-recent-empty { padding: 10px 12px; margin: 0; font-size: 12px; color: var(--text-muted); }
/* A one-column section (a DocType with no Column Breaks) becomes a two-column grid; wide fields span both */
HTML .form-layout .form-column.col-sm-12 > form { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0 24px; }
HTML .form-layout .form-column .frappe-control.input-max-width { max-width: none; }
HTML .form-layout .form-column.col-sm-12 > form > .frappe-control:is([data-fieldtype="Table"], [data-fieldtype="Small Text"],
  [data-fieldtype="Text"], [data-fieldtype="Long Text"], [data-fieldtype="Text Editor"], [data-fieldtype="Markdown Editor"],
  [data-fieldtype="Code"], [data-fieldtype="HTML Editor"], [data-fieldtype="HTML"], [data-fieldtype="Table MultiSelect"],
  [data-fieldtype="Heading"], [data-fieldtype="Attach Image"]) { grid-column: 1 / -1; }
HTML .form-layout .form-grid .grid-heading-row { background: #f2f5f7; }
HTML .form-layout .form-grid .grid-heading-row .static-area { font-size: 11px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--text-muted); }
HTML .form-layout .form-grid .grid-body .rows .grid-row:nth-child(even) .data-row { background: color-mix(in srgb, var(--primary) 3%, #ffffff); }
"""
