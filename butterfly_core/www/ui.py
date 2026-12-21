"""Full-screen web app for UI Screens: /ui opens home, /ui/<screen> opens a screen (SDD section 9).
Guests are sent to sign in. The screen itself is fetched by the page from
butterfly_core.ui.api.get_screen, which checks the user's roles."""

import frappe

no_cache = 1


def _screen_from_path() -> str:
	screen = frappe.form_dict.get("screen")
	if not screen:
		path = (frappe.local.request.path if getattr(frappe.local, "request", None) else "").strip("/")
		screen = path[3:] if path.startswith("ui/") else ""
	return screen or "home"


def get_context(context):
	screen = _screen_from_path()
	if frappe.session.user == "Guest":
		target = "/ui/" + screen if screen != "home" else "/ui"
		frappe.local.flags.redirect_location = "/login?redirect-to=" + frappe.utils.quote(target)
		raise frappe.Redirect(302)  # temporary: a cached 301 would keep signed-in users on the login page
	context.no_header = context.no_footer = True
	context.no_breadcrumbs = True
	context.csrf_token = frappe.sessions.get_csrf_token()
	context.ui_boot = _script_safe({
		"screen": screen,
		"user": frappe.session.user,
		"full_name": frappe.utils.get_fullname(frappe.session.user),
		"lang": frappe.db.get_value("User", frappe.session.user, "language") or frappe.local.lang or "en",
		"draft": frappe.form_dict.get("draft") in ("1", 1, "true"),
		"theme_draft": frappe.form_dict.get("theme_draft") in ("1", 1, "true"),
	})


def _script_safe(obj) -> str:
	# JSON placed inside a <script> element: "</" must not close it.
	return frappe.as_json(obj).replace("</", "<\\/")
