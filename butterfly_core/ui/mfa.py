# Copyright (c) 2026, Butterfly Group.
"""Set up the authenticator app while signed in, so Frappe's two-factor sign-in needs no email.

Frappe's own first-time setup for "OTP App" mails a QR code link. This lets a signed-in user scan the
QR code in the Desk and prove it with one code; Frappe then asks for a code at every sign-in for the
roles that have "Two Factor Authentication" ticked. Fingerprint or face for single decisions (Sommoti M6)
is separate and unchanged.
"""

import pyotp

import frappe
from frappe import _
from frappe import twofactor as tf


def _issuer() -> str:
	return frappe.get_system_settings("otp_issuer_name") or "Frappe Framework"


def status(user: str | None = None) -> dict:
	user = user or frappe.session.user
	if user in ("Guest",):
		return {"required": False, "enrolled": False, "site_on": False}
	from butterfly_core.ui import common, versions

	v = versions.live_theme_version()
	t = frappe.parse_json(v.theme_json or "{}") if v else {}
	roles = set(common.lines_of(t, "mfa_roles")) or {"All"}
	# Required by the theme's role list, whether or not it is switched on yet, so people can set up first.
	required = "All" in roles or bool(roles & set(frappe.get_roles(user)))
	return {
		"required": required,
		"enrolled": bool(tf.get_default(user + "_otplogin")),
		"site_on": bool(frappe.get_system_settings("enable_two_factor_auth")),
		"method": frappe.get_system_settings("two_factor_method") or "OTP App",
	}


@frappe.whitelist(methods=["GET", "POST"])
def setup():
	"""QR code (base64 SVG) and secret for the signed-in user's authenticator app."""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Sign in first."), frappe.PermissionError)
	secret = tf.get_otpsecret_for_(user)
	uri = pyotp.TOTP(secret).provisioning_uri(user, issuer_name=_issuer())
	return {"qr_svg": tf.get_qr_svg_code(uri).decode(), "secret": secret, "issuer": _issuer(), **status(user)}


@frappe.whitelist(methods=["POST"])
def confirm(code: str):
	"""Checks one code from the app; from then on Frappe asks for a code at sign-in (where required)."""
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Sign in first."), frappe.PermissionError)
	code = (code or "").replace(" ", "")
	if not code.isdigit() or not pyotp.TOTP(tf.get_otpsecret_for_(user)).verify(code, valid_window=1):
		frappe.throw(_("That code didn't match. Check the time on your phone and try the newest code."), title=_("Try again"))
	tf.set_default(user + "_otplogin", 1)
	frappe.db.commit()
	return status(user)


def apply_from_theme(tokens: dict):
	"""Called when a theme version goes live: two-factor follows the UI Theme's "Two-factor sign-in" and
	"Roles that need two-factor". With it off, only the site switch is turned off and role flags are left as they are."""
	from butterfly_core.ui import common

	on = common.is_on(tokens, "mfa_enabled")
	frappe.db.set_single_value("System Settings", "enable_two_factor_auth", 1 if on else 0)
	if on:
		frappe.db.set_single_value("System Settings", "two_factor_method", "OTP App")
		roles = set(common.lines_of(tokens, "mfa_roles")) or {"All"}
		for role in frappe.get_all("Role", pluck="name"):
			frappe.db.set_value("Role", role, "two_factor_auth", 1 if role in roles else 0, update_modified=False)
	frappe.clear_cache()


def break_glass_off():
	"""Recovery: bench --site <site> execute butterfly_core.ui.mfa.break_glass_off
	Turns two-factor sign-in off at once, whatever the theme says, and leaves a note in the Error Log.
	The next theme publish applies the theme's setting again, so also set "Two-factor sign-in" to Off there."""
	frappe.db.set_single_value("System Settings", "enable_two_factor_auth", 0)
	frappe.db.commit()
	frappe.clear_cache()
	frappe.log_error(title="butterfly_core: two-factor turned off with break_glass_off", message="Run from bench by " + (frappe.session.user or "?"))
	frappe.db.commit()
	return "two-factor sign-in is off"
