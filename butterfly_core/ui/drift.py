"""Nightly drift check for screens and the theme (production, ui_edit_mode = locked).

On production every live screen and the theme must be exactly the released files. Anything else
means a row was changed outside the release: report it to Internal Audit through audit.nightly.
"""

import json

import frappe

from . import common, sync, versions


def check() -> list[str]:
	found = []
	shipped = sync.code_screens()
	for name, src in shipped.items():
		row = frappe.db.get_value(common.SCREEN, name, ["template_html", "script", "style", "config_json", "live_version"],
			as_dict=True)
		if not row:
			found.append(f"UI screen {name}: shipped in {src['owner_app']} but missing from the database")
			continue
		live = versions.live_screen_version(name, row.live_version)
		if not live:
			found.append(f"UI screen {name}: no live version")
			continue
		c = versions.screen_content(live)
		actual = common.screen_hash(c["template_html"], c["script"], c["style"], c["config_json"])
		if actual != live.sha256:
			found.append(f"UI screen {name}: live version {live.version_no} content does not match its sha256 (row altered)")
		if live.sha256 != src["code_hash"]:
			found.append(f"UI screen {name}: live version {live.version_no} differs from the released files")
		if common.screen_hash(row.template_html, row.script, row.style, row.config_json) != src["code_hash"]:
			found.append(f"UI screen {name}: working copy differs from the released files")
	for name in frappe.get_all(common.SCREEN, filters={"live_version": (">", 0)}, pluck="name"):
		if name not in shipped:
			found.append(f"UI screen {name}: live on this site but not in any released app")

	src = sync.read_theme(sync.theme_dir())
	live = versions.live_theme_version()
	if src and not live:
		found.append("UI theme: no live version")
	elif live:
		tokens = json.loads(live.theme_json or "{}")
		if common.theme_hash(tokens, live.global_css) != live.sha256:
			found.append(f"UI theme: live version {live.version_no} content does not match its sha256 (row altered)")
		if src and live.sha256 != src["code_hash"]:
			found.append(f"UI theme: live version {live.version_no} differs from the released files")
		theme = frappe.get_single(common.THEME)
		if src and common.theme_hash(common.theme_tokens(theme), theme.global_css) != src["code_hash"]:
			found.append("UI theme: working copy differs from the released files")
	return found
