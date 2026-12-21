"""Write live screens and the live theme back to files, so sandbox edits reach Git and then
production through the release (SDD section 9, sandbox to production).

	bench --site <sandbox> export-ui-screens --app <app> [--screen <name>]
	bench --site <sandbox> export-ui-theme
"""

import json
from pathlib import Path

import frappe

from . import common, sync, versions


def _write(path: Path, text: str):
	path.parent.mkdir(parents=True, exist_ok=True)
	path.write_text(text, encoding="utf-8", newline="")  # byte for byte, so the file hash equals the live hash


def _json(obj) -> str:
	return json.dumps(obj, indent=1, ensure_ascii=False, sort_keys=False, default=str) + "\n"


def _version_json(v, **extra) -> str:
	return _json({"version_no": v.version_no, "sha256": v.sha256, "published_by": v.published_by,
		"change_note": v.change_note or "", "source": v.source, "published_at": str(v.published_at), **extra})


def export_screens(app: str, screen: str | None = None, root: Path | None = None) -> list[str]:
	"""Write each live screen owned by app to <app>/ui/screens/<screen>/. Returns the screens written."""
	dirs = [(a, d) for a, d in sync.screen_dirs() if a == app]
	if root:
		dirs = [(app, Path(root))]
	if not dirs:
		frappe.throw(f"App {app} has no ui_screens hook")
	shipped = sync.code_screens(dirs)
	filters = {"owner_app": app, "live_version": (">", 0)}
	if screen:
		filters["name"] = screen
	names = frappe.get_all(common.SCREEN, filters=filters, pluck="name", order_by="name")
	if screen and not names:
		frappe.throw(f"Screen {screen} of app {app} has no live version")
	done = []
	for name in names:
		doc = frappe.get_doc(common.SCREEN, name)
		live = versions.live_screen_version(name, doc.live_version)
		folder = Path(shipped[name]["folder"]) if name in shipped else dirs[0][1] / name
		spec_path = folder / "screen.json"
		spec = json.loads(spec_path.read_text(encoding="utf-8")) if spec_path.exists() else {}
		spec.update({
			"title": doc.title or name,
			"title_bn": doc.title_bn or "",
			"host": doc.host or "both",
			"roles": [r.role for r in doc.roles],
			"config": common.parse_config(live.config_json),
		})
		if doc.sandbox_only:
			spec["sandbox_only"] = True
		_write(spec_path, _json(spec))
		for field, fname in sync.SCREEN_FILES.items():
			_write(folder / fname, live.get(field) or "")
		_write(folder / "version.json", _version_json(live, screen=name))
		done.append(name)
	return done


def export_theme(root: Path | None = None) -> str:
	"""Write the live theme to butterfly_core/ui/theme/<bml_site_role>/. Returns the folder."""
	live = versions.live_theme_version()
	if not live:
		frappe.throw("This site has no live theme")
	folder = Path(root or sync.theme_root()) / common.site_role()
	tokens = json.loads(live.theme_json or "{}")
	_write(folder / "theme.json", _json({k: tokens.get(k) or "" for k in common.THEME_TOKENS}))
	_write(folder / "theme.css", live.global_css or "")
	_write(folder / "version.json", _version_json(live, site_role=common.site_role()))
	return str(folder)
