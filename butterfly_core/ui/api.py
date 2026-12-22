"""Whitelisted methods of the UI template system (SDD section 9, Appendix B P00).

Reading:  get_screen, get_theme, my_screens
Editing:  save_draft, preview, publish, revert, reset_to_code, history, get_version, list_screens
Theme:    save_theme_draft, publish_theme, revert_theme, reset_theme_to_code, theme_history, get_theme_version

Four eyes: a UI Admin edits the draft; a UI Publisher who is not the last editor publishes it.
Production (site_config ui_edit_mode = "locked"): every write method refuses and sandbox-only
screens (ui-admin, ui-theme) are unavailable.
"""

import json

import frappe
from frappe import _
from frappe.utils import cint

from . import common, sync, versions


# Reading ---------------------------------------------------------------------------------------

def _unavailable():
	frappe.throw(_("Screen unavailable"), frappe.PermissionError, title=_("Screen unavailable"))


def _require_login():
	if frappe.session.user == "Guest":
		frappe.throw(_("Please sign in."), frappe.PermissionError)


def screen_roles(screen: str) -> list[str]:
	return frappe.get_all("UI Screen Role", filters={"parent": screen, "parenttype": common.SCREEN}, pluck="role")


def may_open(screen: str, user_roles: set | None = None) -> bool:
	"""The user holds one of the screen's roles. A screen without roles is for System Managers only."""
	user_roles = user_roles if user_roles is not None else set(frappe.get_roles())
	return bool(set(screen_roles(screen) or ["System Manager"]) & user_roles)


@frappe.whitelist()
def get_screen(screen: str, draft: int = 0, host: str | None = None) -> dict:
	"""The live version of a screen, if it is enabled and the user holds one of its roles.
	draft=1 returns the working copy instead, to UI Admins only (preview)."""
	_require_login()
	row = frappe.db.get_value(common.SCREEN, screen, ["name", "title", "title_bn", "host", "enabled", "sandbox_only",
		"template_html", "script", "style", "config_json", "live_version"], as_dict=True)
	if not row or not row.enabled or (row.sandbox_only and common.is_locked()):
		_unavailable()
	if host and row.host not in ("both", host):
		_unavailable()
	if cint(draft):
		# Preview: UI Admins see every draft, whatever roles the screen is for.
		common.refuse_if_locked()
		common.require_role(common.UI_ADMIN)
		content, version_no = versions.screen_content(row), None
	elif not may_open(screen):
		_unavailable()
	else:
		v = versions.live_screen_version(screen, row.live_version)
		if not v:
			_unavailable()
		content, version_no = versions.screen_content(v), v.version_no
	return {
		"screen": row.name,
		"title": row.title or row.name,
		"title_bn": row.title_bn or "",
		"host": row.host,
		"template_html": content["template_html"],
		"script": content["script"],
		"style": content["style"],
		"config": common.parse_config(content["config_json"]),
		"version_no": version_no,
		"draft": bool(cint(draft)),
	}


@frappe.whitelist()
def get_theme(draft: int = 0) -> dict:
	"""The live site theme (or the draft, for UI Admins) as tokens and as CSS variables."""
	_require_login()
	if cint(draft):
		common.require_role(common.UI_ADMIN)
		content, version_no = versions.theme_content(frappe.get_single(common.THEME)), None
	else:
		v = versions.live_theme_version()
		if not v:
			return {"tokens": {}, "global_css": "", "css": "", "version_no": None}
		content = {"tokens": json.loads(v.theme_json or "{}"), "global_css": v.global_css or ""}
		version_no = v.version_no
	return {**content, "css": common.theme_css(content["tokens"], content["global_css"]), "version_no": version_no}


@frappe.whitelist()
def my_screens() -> list[dict]:
	"""Screens the user may open (for the home launcher), with the tile settings from config_json.tile."""
	_require_login()
	roles = set(frappe.get_roles())
	out = []
	for s in frappe.get_all(common.SCREEN, filters={"enabled": 1, "live_version": (">", 0)},
			fields=["name", "title", "title_bn", "host", "sandbox_only", "owner_app"], order_by="name"):
		if s.name in (common.COMMON_SCREEN, common.HOME_SCREEN) or (s.sandbox_only and common.is_locked()):
			continue
		if not may_open(s.name, roles):
			continue
		v = versions.live_screen_version(s.name)
		tile = common.parse_config(v.config_json if v else None).get("tile") or {}
		if tile.get("hidden"):
			continue
		out.append({"screen": s.name, "title": s.title or s.name, "title_bn": s.title_bn or "", "host": s.host,
			"app": s.owner_app, "group": tile.get("group") or s.owner_app, "icon": tile.get("icon") or "",
			"order": cint(tile.get("order")), "badge_method": tile.get("badge_method") or ""})
	return sorted(out, key=lambda t: (t["group"] or "", t["order"], t["title"]))


# Editing screens -------------------------------------------------------------------------------

def _editable(screen: str):
	common.refuse_if_locked()
	if not frappe.db.exists(common.SCREEN, screen):
		frappe.throw(_("Screen {0} not found").format(screen), frappe.DoesNotExistError)
	return frappe.get_doc(common.SCREEN, screen)


def _live_sha(screen: str) -> str | None:
	v = versions.live_screen_version(screen)
	return v.sha256 if v else None


@frappe.whitelist(methods=["POST"])
def save_draft(screen: str, html: str | None = None, script: str | None = None, style: str | None = None,
		config_json: str | None = None) -> dict:
	"""Save the working copy of a screen. UI Admin only; the live version is not changed."""
	common.refuse_if_locked()
	common.require_role(common.UI_ADMIN)
	doc = _editable(screen)
	for field, val in (("template_html", html), ("script", script), ("style", style)):
		if val is not None:
			doc.set(field, val)
	if config_json is not None:
		doc.config_json = common.dump_config(config_json)
	sha = common.screen_hash(doc.template_html, doc.script, doc.style, doc.config_json)
	doc.draft_dirty = 0 if sha == _live_sha(screen) else 1
	doc.last_edited_by = frappe.session.user
	doc.save(ignore_permissions=True)
	return {"screen": screen, "draft_dirty": doc.draft_dirty, "sha256": sha, "last_edited_by": doc.last_edited_by}


@frappe.whitelist()
def preview(screen: str) -> dict:
	"""The draft of a screen, for UI Admins only."""
	common.require_role(common.UI_ADMIN)
	return get_screen(screen, draft=1)


@frappe.whitelist(methods=["POST"])
def publish(screen: str, change_note: str = "") -> dict:
	"""Make the draft live as a new version. UI Publisher only, and not the person who last edited it."""
	common.refuse_if_locked()
	common.require_role(common.UI_PUBLISHER)
	doc = _editable(screen)
	if not cint(doc.draft_dirty):
		frappe.throw(_("Nothing to publish: the draft is the same as the live version."), title=_("Nothing to publish"))
	if doc.last_edited_by == frappe.session.user:
		frappe.throw(_("You edited this draft, so another UI Publisher must publish it (four eyes)."),
			frappe.PermissionError, title=_("Four eyes"))
	if not (change_note or "").strip():
		frappe.throw(_("Please give a change note."), title=_("Change note"))
	v = versions.publish_screen(screen, doc, "override", change_note)
	return _version_info(v)


@frappe.whitelist(methods=["POST"])
def revert(screen: str, version_no: int) -> dict:
	"""Publish the content of an earlier version again, as a new version with source "revert"."""
	common.refuse_if_locked()
	common.require_role(common.UI_PUBLISHER)
	_editable(screen)
	old = versions.live_screen_version(screen, cint(version_no))
	if not old:
		frappe.throw(_("Version {0} of {1} not found").format(version_no, screen), frappe.DoesNotExistError)
	content = versions.screen_content(old)
	frappe.db.set_value(common.SCREEN, screen, content)  # draft follows the live version
	v = versions.publish_screen(screen, content, "revert", _("Revert to version {0}").format(old.version_no))
	return _version_info(v)


@frappe.whitelist(methods=["POST"])
def reset_to_code(screen: str) -> dict:
	"""Drop the override: publish the shipped files as a new version with source "code"."""
	common.refuse_if_locked()
	common.require_role(common.UI_PUBLISHER)
	_editable(screen)
	src = sync.code_screens().get(screen)
	if not src:
		frappe.throw(_("Screen {0} has no shipped files").format(screen), title=_("No code version"))
	content = versions.screen_content(src)
	frappe.db.set_value(common.SCREEN, screen, {**content, "code_hash": src["code_hash"]})
	v = versions.publish_screen(screen, content, "code", _("Reset to the shipped files"))
	return _version_info(v)


def _version_info(v) -> dict:
	return {"screen": v.get("screen"), "version_no": v.version_no, "source": v.source, "sha256": v.sha256,
		"published_by": v.published_by, "published_at": str(v.published_at), "change_note": v.change_note,
		"row_hash": v.row_hash}


def _require_editor():
	roles = set(frappe.get_roles())
	if frappe.session.user == "Guest" or not roles & set(common.ROLES):
		frappe.throw(_("You need the UI Admin or UI Publisher role for this."), frappe.PermissionError)


@frappe.whitelist()
def history(screen: str) -> list[dict]:
	_require_editor()
	return frappe.get_all(common.SCREEN_VERSION, filters={"screen": screen},
		fields=["version_no", "source", "sha256", "change_note", "published_by", "published_at", "row_hash"],
		order_by="version_no desc")


@frappe.whitelist()
def get_version(screen: str, version_no: int) -> dict:
	_require_editor()
	v = versions.live_screen_version(screen, cint(version_no))
	if not v:
		frappe.throw(_("Version not found"), frappe.DoesNotExistError)
	return {**versions.screen_content(v), **_version_info(v)}


@frappe.whitelist()
def list_screens() -> dict:
	"""Everything the editor needs for its list."""
	common.refuse_if_locked()
	_require_editor()
	rows = frappe.get_all(common.SCREEN, fields=["name", "title", "owner_app", "host", "enabled", "sandbox_only",
		"live_version", "override", "code_newer", "draft_dirty", "last_edited_by", "modified"], order_by="owner_app, name")
	roles = set(frappe.get_roles())
	return {"screens": rows, "me": frappe.session.user, "is_admin": common.UI_ADMIN in roles,
		"is_publisher": common.UI_PUBLISHER in roles, "edit_mode": common.edit_mode()}


# Theme -----------------------------------------------------------------------------------------

def _live_theme_sha() -> str | None:
	v = versions.live_theme_version()
	return v.sha256 if v else None


@frappe.whitelist(methods=["POST"])
def save_theme_draft(tokens: str | dict | None = None, global_css: str | None = None) -> dict:
	common.refuse_if_locked()
	common.require_role(common.UI_ADMIN)
	theme = frappe.get_single(common.THEME)
	tokens = json.loads(tokens) if isinstance(tokens, str) else (tokens or {})
	for k in common.THEME_TOKENS:
		if k in tokens:
			theme.set(k, tokens[k] or "")
	if global_css is not None:
		theme.global_css = global_css
	sha = common.theme_hash(common.theme_tokens(theme), theme.global_css)
	theme.draft_dirty = 0 if sha == _live_theme_sha() else 1
	theme.last_edited_by = frappe.session.user
	theme.save(ignore_permissions=True)
	return {"draft_dirty": theme.draft_dirty, "sha256": sha, "last_edited_by": theme.last_edited_by}


@frappe.whitelist(methods=["POST"])
def publish_theme(change_note: str = "") -> dict:
	common.refuse_if_locked()
	common.require_role(common.UI_PUBLISHER)
	theme = frappe.get_single(common.THEME)
	if not cint(theme.draft_dirty):
		frappe.throw(_("Nothing to publish: the theme draft is the same as the live theme."), title=_("Nothing to publish"))
	if theme.last_edited_by == frappe.session.user:
		frappe.throw(_("You edited this theme draft, so another UI Publisher must publish it (four eyes)."),
			frappe.PermissionError, title=_("Four eyes"))
	if not (change_note or "").strip():
		frappe.throw(_("Please give a change note."), title=_("Change note"))
	v = versions.publish_theme(common.theme_tokens(theme), theme.global_css, "override", change_note)
	return _version_info(v)


def _set_theme_draft(tokens: dict, css: str, code_hash: str | None = None):
	for k in common.THEME_TOKENS:
		frappe.db.set_single_value(common.THEME, k, tokens.get(k) or "")
	frappe.db.set_single_value(common.THEME, "global_css", css or "")
	if code_hash:
		frappe.db.set_single_value(common.THEME, "code_hash", code_hash)


@frappe.whitelist(methods=["POST"])
def revert_theme(version_no: int) -> dict:
	common.refuse_if_locked()
	common.require_role(common.UI_PUBLISHER)
	old = versions.live_theme_version(cint(version_no))
	if not old:
		frappe.throw(_("Theme version {0} not found").format(version_no), frappe.DoesNotExistError)
	tokens = json.loads(old.theme_json or "{}")
	_set_theme_draft(tokens, old.global_css)
	v = versions.publish_theme(tokens, old.global_css, "revert", _("Revert to version {0}").format(old.version_no))
	return _version_info(v)


@frappe.whitelist(methods=["POST"])
def reset_theme_to_code() -> dict:
	common.refuse_if_locked()
	common.require_role(common.UI_PUBLISHER)
	src = sync.read_theme(sync.theme_dir())
	if not src:
		frappe.throw(_("No theme files are shipped for this site"), title=_("No code version"))
	_set_theme_draft(src["tokens"], src["global_css"], src["code_hash"])
	v = versions.publish_theme(src["tokens"], src["global_css"], "code", _("Reset to the shipped theme"))
	return _version_info(v)


@frappe.whitelist()
def theme_history() -> dict:
	_require_editor()
	theme = frappe.get_single(common.THEME)
	roles = set(frappe.get_roles())
	return {
		"versions": frappe.get_all(common.THEME_VERSION, fields=["version_no", "source", "sha256", "change_note",
			"published_by", "published_at", "site_role"], order_by="version_no desc"),
		"draft": {**common.theme_tokens(theme), "global_css": theme.global_css or ""},
		"status": {"live_version": theme.live_version, "override": theme.override, "code_newer": theme.code_newer,
			"draft_dirty": theme.draft_dirty, "last_edited_by": theme.last_edited_by, "site_role": common.site_role()},
		"me": frappe.session.user, "is_admin": common.UI_ADMIN in roles, "is_publisher": common.UI_PUBLISHER in roles,
		"edit_mode": common.edit_mode(),
	}


@frappe.whitelist()
def get_theme_version(version_no: int) -> dict:
	_require_editor()
	v = versions.live_theme_version(cint(version_no))
	if not v:
		frappe.throw(_("Theme version not found"), frappe.DoesNotExistError)
	return {"tokens": json.loads(v.theme_json or "{}"), "global_css": v.global_css or "", **_version_info(v)}


@frappe.whitelist(allow_guest=True, methods=["GET"])
def desk_theme_css():
	"""The live site theme as CSS for Frappe Desk (hooks.app_include_css). Revalidated on every load,
	so a newly published theme shows on the next page refresh."""
	from werkzeug.wrappers import Response

	v = versions.live_theme_version()
	css = common.desk_css(json.loads(v.theme_json or "{}")) if v else ""
	resp = Response(f"/* UI Theme v{v.version_no if v else 0} */\n" + css, mimetype="text/css")
	resp.headers["Cache-Control"] = "no-cache"
	return resp


# ---- Shared DocType new/edit layout (doc-form screen) and the Desk script ----------------------

_LAYOUT = {"Section Break", "Column Break", "Tab Break"}
_SKIP = {"HTML", "Button", "Image", "Fold", "Heading", "Password", "Geolocation", "Signature", "Barcode", "Icon",
	"Table MultiSelect", "Duration", "JSON"}
_FIELD_KEYS = ("fieldname", "fieldtype", "label", "options", "reqd", "read_only", "hidden", "default", "depends_on",
	"mandatory_depends_on", "read_only_depends_on", "description", "in_list_view", "allow_on_submit", "bold",
	"precision", "length", "non_negative", "fetch_from", "collapsible")


def doc_form_doctypes() -> list[str]:
	"""DocTypes chosen on the Site theme screen ("DocTypes with the new layout") that the user may read.
	Only these get the doc-form layout and the dashboard list; every other DocType keeps the default look."""
	if frappe.session.user == "Guest":
		return []
	v = versions.live_theme_version()
	tokens = json.loads(v.theme_json or "{}") if v else {}
	out = []
	for dt in common.layout_doctypes(tokens):
		if frappe.db.exists("DocType", dt) and not frappe.get_meta(dt).istable and frappe.has_permission(dt, "read"):
			out.append(dt)
	return out


@frappe.whitelist()
def layout_doctypes() -> list[str]:
	"""The DocTypes with the new layout that the user may open (doc-form screen picker)."""
	_require_login()
	return doc_form_doctypes()


def boot_session(bootinfo):
	"""hooks.boot_session: tells the Desk script which DocTypes open in the shared layout."""
	try:
		bootinfo.bfx_layout = {"doctypes": doc_form_doctypes()}
	except Exception:
		frappe.log_error(title="butterfly_core: doc-form boot")
		bootinfo.bfx_layout = {"doctypes": []}


def _meta_dict(dt: str) -> dict:
	meta = frappe.get_meta(dt)
	fields = []
	for df in meta.fields:
		if df.fieldtype in _SKIP:
			continue
		d = {k: df.get(k) for k in _FIELD_KEYS if df.get(k) not in (None, "", 0)}
		d["fieldtype"] = df.fieldtype
		fields.append(d)
	return {"name": meta.name, "title_field": meta.title_field or "", "is_submittable": cint(meta.is_submittable),
		"istable": cint(meta.istable), "autoname": meta.autoname or "", "fields": fields,
		"has_status": bool(meta.get_field("status")), "image_field": meta.image_field or ""}


@frappe.whitelist()
def doc_form_meta(doctype: str) -> dict:
	"""A trimmed meta of a DocType and of its child tables, for the doc-form screen. Needs read permission."""
	_require_login()
	if not frappe.has_permission(doctype, "read"):
		raise frappe.PermissionError(_("You can't open {0}.").format(doctype))
	main = _meta_dict(doctype)
	children = {}
	for f in main["fields"]:
		if f["fieldtype"] == "Table" and f.get("options"):
			children[f["options"]] = _meta_dict(f["options"])
	perms = {p: bool(frappe.has_permission(doctype, p)) for p in ("create", "write", "submit", "cancel")}
	return {"meta": main, "children": children, "perms": perms}


@frappe.whitelist(allow_guest=True, methods=["GET"])
def desk_js():
	"""The Desk script (hooks.app_include_js): list view header and KPI cards, and the switch from the
	classic form to the doc-form layout for opted-in DocTypes."""
	from pathlib import Path

	from werkzeug.wrappers import Response

	js = (Path(__file__).parent / "desk" / "bfx_desk.js").read_text(encoding="utf-8")
	resp = Response(js, mimetype="text/javascript")
	resp.headers["Cache-Control"] = "no-cache"
	return resp
