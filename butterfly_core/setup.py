import frappe

# Internal Audit reads the audit chain; UI Admin edits screens and the theme in the sandbox;
# UI Publisher (another person) publishes them (SDD section 9, roles and four eyes).
ROLES = ["Internal Audit", "UI Admin", "UI Publisher"]


def ensure_roles():
	for r in ROLES:
		if not frappe.db.exists("Role", r):
			frappe.get_doc({"doctype": "Role", "role_name": r, "desk_access": 1}).insert(ignore_permissions=True)


def after_install():
	ensure_roles()
