"""Load the screens and the theme shipped in code into the database (after_migrate).

Each app declares its screen folders with the hook  ui_screens = ["<app>/ui/screens"].
A screen is a folder  <screen>/screen.json, screen.html, screen.js, screen.css.

For each screen:
  * new screen                     -> UI Screen created, code published as version 1 (source "code")
  * live version came from code    -> changed code is published as a new code version
  * live version is an override    -> the override stays live, "code is newer" is flagged for the editor
  * ui_edit_mode = locked          -> the released files always become live (production takes only releases)

The theme works the same way from butterfly_core/ui/theme/<bml_site_role>/ (theme.json, theme.css),
falling back to butterfly_core/ui/theme/default/.
"""

import json
import os
from pathlib import Path

import frappe

from . import common, versions

SCREEN_FILES = {"template_html": "screen.html", "script": "screen.js", "style": "screen.css"}


def screen_dirs() -> list[tuple[str, Path]]:
	"""(app, folder) for every ui_screens hook of the apps installed on this site."""
	out = []
	for app in frappe.get_installed_apps():
		for rel in frappe.get_hooks("ui_screens", app_name=app) or []:
			base = (Path(frappe.get_app_path(app)).parent / rel).resolve()
			if base.is_dir() and (app, base) not in out:
				out.append((app, base))
	return out


def read_text(p: Path) -> str:
	return p.read_text(encoding="utf-8") if p.exists() else ""


def read_screen(app: str, folder: Path) -> dict:
	spec = json.loads(read_text(folder / "screen.json") or "{}")
	src = {
		"screen_name": spec.get("screen_name") or folder.name,
		"owner_app": app,
		"folder": str(folder),
		"title": spec.get("title") or folder.name,
		"title_bn": spec.get("title_bn") or "",
		"host": spec.get("host") or "both",
		"enabled": 1 if spec.get("enabled", True) else 0,
		"sandbox_only": 1 if spec.get("sandbox_only") else 0,
		"roles": spec.get("roles") or [],
		"config_json": common.dump_config(spec.get("config") or {}),
	}
	for field, fname in SCREEN_FILES.items():
		src[field] = read_text(folder / fname)
	src["code_hash"] = common.screen_hash(src["template_html"], src["script"], src["style"], src["config_json"])
	return src


def code_screens(dirs: list[tuple[str, Path]] | None = None) -> dict[str, dict]:
	out = {}
	for app, base in (screen_dirs() if dirs is None else dirs):
		for spec in sorted(Path(base).glob("*/screen.json")):
			src = read_screen(app, spec.parent)
			out[src["screen_name"]] = src
	return out


def _set_meta(doc, src):
	for f in ("title", "title_bn", "owner_app", "host", "sandbox_only"):
		doc.set(f, src[f])
	have = [r.role for r in doc.get("roles") or []]
	if have != list(src["roles"]):
		doc.set("roles", [])
		for role in src["roles"]:
			if frappe.db.exists("Role", role):
				doc.append("roles", {"role": role})


def _set_draft(doc, src):
	for f in ("template_html", "script", "style", "config_json"):
		doc.set(f, src[f])
	doc.draft_dirty = 0


def sync_screen(src: dict, published_by: str = "Administrator") -> str:
	name = src["screen_name"]
	note = f"Shipped with {src['owner_app']}"
	if not frappe.db.exists(common.SCREEN, name):
		doc = frappe.new_doc(common.SCREEN)
		doc.screen_name = name
		doc.enabled = src["enabled"]
		_set_meta(doc, src)
		_set_draft(doc, src)
		doc.code_hash = src["code_hash"]
		doc.last_edited_by = None
		doc.insert(ignore_permissions=True)
		versions.publish_screen(name, src, "code", note, published_by)
		return "created"

	doc = frappe.get_doc(common.SCREEN, name)
	_set_meta(doc, src)
	code_changed = doc.code_hash != src["code_hash"]
	doc.code_hash = src["code_hash"]
	live = versions.live_screen_version(name)
	live_sha = live.sha256 if live else None
	locked = common.is_locked()

	if live_sha == src["code_hash"]:
		doc.code_newer = 0
		doc.save(ignore_permissions=True)
		return "unchanged"
	if live is None or locked or not doc.override:
		if locked or not doc.draft_dirty:
			_set_draft(doc, src)
		doc.code_newer = 0
		doc.save(ignore_permissions=True)
		versions.publish_screen(name, src, "code", note, published_by)
		return "published"
	if code_changed:
		doc.code_newer = 1
	doc.save(ignore_permissions=True)
	return "code-newer" if doc.code_newer else "override"


def sync_screens(dirs: list[tuple[str, Path]] | None = None) -> dict[str, str]:
	return {name: sync_screen(src) for name, src in code_screens(dirs).items()}


# Theme ---------------------------------------------------------------------------------------

def theme_root() -> Path:
	return Path(frappe.get_app_path("butterfly_core", "ui", "theme"))


def theme_dir(role: str | None = None, root: Path | None = None) -> Path:
	root = root or theme_root()
	folder = root / (role or common.site_role())
	return folder if (folder / "theme.json").exists() else root / "default"


def read_theme(folder: Path) -> dict | None:
	if not (folder / "theme.json").exists():
		return None
	data = json.loads(read_text(folder / "theme.json") or "{}")
	tokens = {k: data.get(k) or "" for k in common.THEME_TOKENS}
	css = read_text(folder / "theme.css")
	return {"tokens": tokens, "global_css": css, "code_hash": common.theme_hash(tokens, css), "folder": str(folder)}


def sync_theme(folder: Path | None = None, published_by: str = "Administrator") -> str:
	src = read_theme(folder or theme_dir())
	if not src:
		return "no theme files"
	theme = frappe.get_single(common.THEME)
	code_changed = theme.code_hash != src["code_hash"]
	theme.code_hash = src["code_hash"]
	theme.site_role = common.site_role()
	live = versions.live_theme_version()
	live_sha = live.sha256 if live else None
	note = f"Shipped theme {Path(src['folder']).name}"

	def take_code():
		for k, v in src["tokens"].items():
			theme.set(k, v)
		theme.global_css = src["global_css"]
		theme.draft_dirty = 0

	if live_sha == src["code_hash"]:
		theme.code_newer = 0
		theme.save(ignore_permissions=True)
		return "unchanged"
	if live is None or common.is_locked() or not theme.override:
		if common.is_locked() or not theme.draft_dirty or live is None:
			take_code()
		theme.code_newer = 0
		theme.save(ignore_permissions=True)
		versions.publish_theme(src["tokens"], src["global_css"], "code", note, published_by)
		return "published"
	if code_changed:
		theme.code_newer = 1
	theme.save(ignore_permissions=True)
	return "code-newer" if theme.code_newer else "override"


def after_migrate():
	"""hooks.after_migrate: roles, screens and theme from the release."""
	from butterfly_core import setup

	setup.ensure_roles()
	frappe.flags.ui_release_sync = True
	try:
		result = {"screens": sync_screens(), "theme": sync_theme()}
	finally:
		frappe.flags.ui_release_sync = False
	frappe.db.commit()
	changed = {k: v for k, v in result["screens"].items() if v != "unchanged"}
	if changed or result["theme"] != "unchanged":
		print(f"UI sync: screens {changed or 'unchanged'}; theme {result['theme']}")
	return result
