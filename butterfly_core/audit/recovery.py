"""After a restore: replay every insert-only chain from the locked copy, then verify (runbook section 6)."""

import frappe

from . import chain, triggers


def replay_all() -> dict:
	out = {"replayed": [], "verify": [], "missing_triggers": []}
	for name in frappe.get_all("Audit Chain Head", pluck="name"):
		out["replayed"].append(chain.replay(name))
		out["verify"].append(chain.verify(name))
	triggers.install()
	out["missing_triggers"] = triggers.missing()
	frappe.db.commit()
	bad = [v for v in out["verify"] if not v["ok"]] + [r for r in out["replayed"] if r["orphans"]]
	if bad:
		frappe.log_error(frappe.as_json(bad), "Restore: records need Internal Audit review")
	print(frappe.as_json(out))
	return out
