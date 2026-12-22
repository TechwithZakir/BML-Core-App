"""Writing UI Screen Version and UI Theme Version rows (insert-only, on the core audit chain)."""

import frappe
from frappe.utils import now_datetime

from . import common


def _next_version(doctype: str, screen: str | None = None) -> int:
	if screen is None:
		n = frappe.db.sql(f"select max(version_no) from `tab{doctype}`")
	else:
		n = frappe.db.sql(f"select max(version_no) from `tab{doctype}` where screen=%s", screen)
	return int(n[0][0] or 0) + 1


def screen_content(src) -> dict:
	get = src.get if hasattr(src, "get") else lambda k: getattr(src, k, None)
	return {"template_html": get("template_html") or "", "script": get("script") or "", "style": get("style") or "",
		"config_json": common.dump_config(get("config_json"))}


def live_screen_version(screen: str, version_no: int | None = None):
	if version_no is None:
		version_no = frappe.db.get_value(common.SCREEN, screen, "live_version")
	if not version_no:
		return None
	name = frappe.db.get_value(common.SCREEN_VERSION, {"screen": screen, "version_no": version_no}, "name")
	return frappe.get_doc(common.SCREEN_VERSION, name) if name else None


def publish_screen(screen: str, content: dict, source: str, change_note: str = "", published_by: str | None = None):
	"""Insert the next version of a screen and make it live. Caller has checked permissions."""
	frappe.db.sql(f"select name from `tab{common.SCREEN}` where name=%s for update", screen)  # serialise per screen
	content = screen_content(content)
	sha = common.screen_hash(content["template_html"], content["script"], content["style"], content["config_json"])
	v = frappe.get_doc({
		"doctype": common.SCREEN_VERSION,
		"screen": screen,
		"version_no": _next_version(common.SCREEN_VERSION, screen),
		"source": source,
		**content,
		"sha256": sha,
		"change_note": (change_note or "").strip(),
		"published_by": published_by or frappe.session.user,
		"published_at": now_datetime(),
	})
	v.insert(ignore_permissions=True)
	code_hash = frappe.db.get_value(common.SCREEN, screen, "code_hash")
	draft = frappe.db.get_value(common.SCREEN, screen, ["template_html", "script", "style", "config_json"], as_dict=True)
	draft_sha = common.screen_hash(draft.template_html, draft.script, draft.style, draft.config_json)
	values = {
		"live_version": v.version_no,
		"override": 0 if (code_hash and sha == code_hash) else 1,
		"draft_dirty": 0 if draft_sha == sha else 1,
	}
	if source == "code" or not code_hash or sha == code_hash:
		values["code_newer"] = 0
	frappe.db.set_value(common.SCREEN, screen, values, update_modified=True)
	return v


def theme_content(src) -> dict:
	tokens = common.theme_tokens(src)
	get = src.get if hasattr(src, "get") else lambda k: getattr(src, k, None)
	return {"tokens": tokens, "global_css": get("global_css") or ""}


def live_theme_version(version_no: int | None = None):
	if version_no is None:
		version_no = frappe.db.get_single_value(common.THEME, "live_version")
	if not version_no:
		return None
	name = frappe.db.get_value(common.THEME_VERSION, {"version_no": version_no}, "name")
	return frappe.get_doc(common.THEME_VERSION, name) if name else None


def publish_theme(tokens: dict, global_css: str, source: str, change_note: str = "", published_by: str | None = None):
	frappe.db.sql("select field from `tabSingles` where doctype=%s for update", common.THEME)  # serialise theme publishes
	tokens = {k: (tokens.get(k) or "") for k in common.THEME_TOKENS}
	sha = common.theme_hash(tokens, global_css)
	v = frappe.get_doc({
		"doctype": common.THEME_VERSION,
		"version_no": _next_version(common.THEME_VERSION),
		"source": source,
		"site_role": common.site_role(),
		"sha256": sha,
		"theme_json": frappe.as_json(tokens, indent=1),
		"global_css": global_css or "",
		"change_note": (change_note or "").strip(),
		"published_by": published_by or frappe.session.user,
		"published_at": now_datetime(),
	})
	v.insert(ignore_permissions=True)
	theme = frappe.get_single(common.THEME)
	draft_sha = common.theme_hash(common.theme_tokens(theme), theme.global_css)
	values = {
		"live_version": v.version_no,
		"override": 0 if (theme.code_hash and sha == theme.code_hash) else 1,
		"draft_dirty": 0 if draft_sha == sha else 1,
	}
	if source == "code" or sha == theme.code_hash:
		values["code_newer"] = 0
	for k, val in values.items():
		frappe.db.set_single_value(common.THEME, k, val)
	# Site settings that live in the theme (two-factor sign-in) follow the version that just went live.
	from butterfly_core.ui import mfa

	mfa.apply_from_theme(tokens)
	return v
