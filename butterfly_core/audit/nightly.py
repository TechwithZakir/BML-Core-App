"""Nightly checks (scheduler, 02:00 BST): hash chains, triggers and production drift.
Any finding is emailed to everyone holding the "Internal Audit" role and logged."""

import frappe

from . import chain, triggers


def run() -> dict:
	result = {"chains": [], "missing_triggers": triggers.missing(), "drift": drift()}
	for name in frappe.get_all("Audit Chain Head", pluck="name"):
		result["chains"].append(chain.verify(name))
	problems = [c for c in result["chains"] if not c["ok"]] or result["missing_triggers"] or result["drift"]
	frappe.get_doc({"doctype": "Audit Check Log", "ok": 0 if problems else 1, "result": frappe.as_json(result)}).insert(ignore_permissions=True)
	if problems:
		recipients = [u.parent for u in frappe.get_all("Has Role", filters={"role": "Internal Audit", "parenttype": "User"}, fields=["parent"])]
		if recipients:
			frappe.sendmail(recipients=recipients, subject=f"[{frappe.local.site}] Audit check found a problem",
				message=f"<pre>{frappe.as_json(result)}</pre>")
	return result


def drift() -> list[str]:
	"""Production lock (Sommoti M21): no Desk customisation, no server scripts."""
	found = []
	if frappe.conf.get("production_locked"):
		for dt in ("Custom Field", "Property Setter", "Client Script", "Server Script", "Custom DocPerm"):
			n = frappe.db.count(dt, {"creation": (">", frappe.utils.add_days(frappe.utils.now_datetime(), -1))})
			if n:
				found.append(f"{n} new {dt} record(s) in the last day")
		if frappe.db.get_single_value("System Settings", "enable_scheduler") is None:
			found.append("System Settings unreadable")
		if frappe.conf.get("server_script_enabled"):
			found.append("server_script_enabled is on")
	from butterfly_core.ui import common as ui_common, drift as ui_drift

	if frappe.conf.get("production_locked") or ui_common.is_locked():
		# Screens and the theme must equal the released files (SDD section 9, sandbox to production).
		found.extend(ui_drift.check())
	return found
