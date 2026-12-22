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
	try:
		required = bool(tf.two_factor_is_enabled_for_(user))
	except Exception:
		required = False
	return {
		"required": required,
		"enrolled": bool(tf.get_default(user + "_otplogin")),
		"site_on": bool(frappe.get_system_settings("enable_two_factor_auth")),
		"method": frappe.get_system_settings("two_factor_method") or "OTP App",
	}


@frappe.whitelist(methods=["GET"])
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
