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
THEME_TOKENS = ("primary_color", "secondary_color", "surface_color", "text_color", "font_family", "radius", "spacing", "logo")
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
	"""The site theme mapped onto Frappe Desk's own CSS variables (light mode only), so the Desk
	matches the UI screens: teal top bar and primary buttons, theme font, radius and page colour."""
	t = {k: _css_safe((tokens.get(k) or "").strip()) for k in THEME_TOKENS}
	root = [":root {"]
	for key, var in THEME_CSS_VARS.items():
		if t.get(key):
			root.append(f"  {var}: {t[key]};")
	root.append("}")
	light = []
	if t["primary_color"]:
		p = t["primary_color"]
		light += [f"  --primary: {p};", f"  --primary-color: {p};", f"  --btn-primary: {p};", f"  --navbar-bg: {p};"]
	if t["surface_color"]:
		light.append(f"  --bg-color: {t['surface_color']};")
	if t["text_color"]:
		light.append(f"  --text-color: {t['text_color']};")
	if t["font_family"]:
		light.append(f"  --font-stack: {t['font_family']};")
	if t["radius"]:
		light += [f"  --border-radius: {t['radius']};", f"  --border-radius-md: {t['radius']};"]
	css = "\n".join(root) + "\n"
	if light:
		css += '[data-theme="light"] {\n' + "\n".join(light) + "\n}\n"
	if t["primary_color"]:
		# White text and icons on the coloured top bar; the search box keeps its own colours.
		css += ('[data-theme="light"] .navbar { border-bottom-color: transparent; }\n'
			'[data-theme="light"] .navbar .navbar-brand, [data-theme="light"] .navbar .nav-link,\n'
			'[data-theme="light"] .navbar .navbar-nav > li > a, [data-theme="light"] .navbar .btn-reset,\n'
			'[data-theme="light"] .navbar .breadcrumb, [data-theme="light"] .navbar .breadcrumb a,\n'
			'[data-theme="light"] .navbar .breadcrumb-item + .breadcrumb-item::before { color: #fff; }\n'
			'[data-theme="light"] .navbar svg.icon { stroke: #fff; }\n'
			'[data-theme="light"] .btn-primary, [data-theme="light"] .btn-primary:hover { color: #fff; }\n')
	return css
