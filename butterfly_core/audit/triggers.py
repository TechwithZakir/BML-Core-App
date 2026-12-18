"""MariaDB triggers that refuse UPDATE and DELETE on insert-only tables.

Installed after every migrate (hooks.after_migrate) for each DocType listed under the
`insert_only_doctypes` hook of any installed app. The nightly drift check confirms they
are still in place, because an account with TRIGGER rights could drop them.
"""

import hashlib

import frappe


def _name(doctype: str, kind: str) -> str:
	return f"bfx_{kind}_{hashlib.sha1(doctype.encode()).hexdigest()[:12]}"


def protected_doctypes() -> list[str]:
	out = []
	for d in frappe.get_hooks("insert_only_doctypes") or []:
		if d not in out:
			out.append(d)
	return out


def install() -> list[str]:
	done = []
	for dt in protected_doctypes():
		table = f"tab{dt}"
		for kind, event in (("noupd", "UPDATE"), ("nodel", "DELETE")):
			name = _name(dt, kind)
			frappe.db.sql_ddl(f"DROP TRIGGER IF EXISTS `{name}`")
			frappe.db.sql_ddl(
				f"CREATE TRIGGER `{name}` BEFORE {event} ON `{table}` FOR EACH ROW "
				f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'BFX-INSERT-ONLY: {dt} cannot be changed or deleted'"
			)
		done.append(dt)
	return done


def missing() -> list[str]:
	"""Protected tables whose triggers are absent (drift)."""
	have = {r[0] for r in frappe.db.sql("select trigger_name from information_schema.triggers where trigger_schema=database()")}
	return [dt for dt in protected_doctypes() if not {_name(dt, "noupd"), _name(dt, "nodel")} <= have]
