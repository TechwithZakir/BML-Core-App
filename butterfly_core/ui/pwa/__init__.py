# Copyright (c) 2026, Butterfly Group.
"""The Desk as an installable phone app (PWA): manifest, icons, offline worker, offline page and web push.

Everything is driven by the live UI Theme (name, colours, logo), so no app or DocType needs its own setup.
Push goes straight from this server to the browser's push service with VAPID keys kept in site config
(bfx_vapid_private_key / bfx_vapid_public_key), never in Git. Record data is never cached on the device.
"""

import base64
import hashlib
import io
import json
from pathlib import Path
from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import get_url, strip_html

from butterfly_core.ui import common, versions

# Apps that get a shortcut on the app icon when they are installed on the site.
SHORTCUTS = (("sommoti", "Sommoti", "/desk/sommoti"), ("nongor", "Nongor", "/desk/nongor"))
DEFAULT_COLOR = "#1d6b43"


def _tokens() -> dict:
	v = versions.live_theme_version()
	return json.loads(v.theme_json or "{}") if v else {}


def _app_name(t: dict | None = None) -> str:
	t = _tokens() if t is None else t
	return (t.get("app_name") or "").strip() or "BML"


def enabled(t: dict | None = None) -> bool:
	"""UI Theme "Installable app" (default on when the theme has no value yet)."""
	t = _tokens() if t is None else t
	return not t.get("pwa_enabled") or common.is_on(t, "pwa_enabled")


def _response(body, mimetype, cache="no-cache"):
	from werkzeug.wrappers import Response

	resp = Response(body, mimetype=mimetype)
	resp.headers["Cache-Control"] = cache
	return resp


@frappe.whitelist(allow_guest=True, methods=["GET"])
def manifest():
	"""The web app manifest: name, colours and icons from the live theme; opens the Desk full-screen."""
	t = _tokens()
	if not enabled(t):
		raise frappe.DoesNotExistError
	color = t.get("primary_color") or DEFAULT_COLOR
	name = _app_name(t)
	icon = "/api/method/butterfly_core.ui.pwa.icon?size="
	installed = set(frappe.get_installed_apps())
	data = {
		"id": "/desk",
		"name": name,
		"short_name": ((t.get("app_short_name") or "").strip() or name)[:12],
		"description": _("{0} on your phone").format(name),
		"start_url": "/desk",
		"scope": "/",
		"display": "standalone",
		"orientation": "portrait",
		"theme_color": color,
		"background_color": t.get("surface_color") or "#ffffff",
		"icons": [
			{"src": icon + "192", "sizes": "192x192", "type": "image/png", "purpose": "any"},
			{"src": icon + "512", "sizes": "512x512", "type": "image/png", "purpose": "any"},
			{"src": icon + "512&maskable=1", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
		],
		"shortcuts": [
			{"name": label, "url": url, "icons": [{"src": icon + "192", "sizes": "192x192", "type": "image/png"}]}
			for app, label, url in SHORTCUTS
			if app in installed
		],
	}
	return _response(json.dumps(data), "application/manifest+json")


@frappe.whitelist(allow_guest=True, methods=["GET"])
def icon(size: int = 192, maskable: int = 0):
	"""A square app icon: the theme logo on white when one is set, else the app's initial on the theme colour."""
	from PIL import Image, ImageDraw, ImageFont

	size = 512 if int(size) > 192 else 192
	t = _tokens()
	color = t.get("primary_color") or DEFAULT_COLOR
	img = None
	logo = t.get("app_icon") or t.get("logo")
	if logo and logo.startswith("/files/"):
		try:
			path = frappe.get_site_path("public", logo.lstrip("/"))
			src = Image.open(path).convert("RGBA")
			img = Image.new("RGBA", (size, size), "white")
			inner = int(size * (0.6 if int(maskable) else 0.8))
			src.thumbnail((inner, inner))
			img.paste(src, ((size - src.width) // 2, (size - src.height) // 2), src)
		except Exception:
			img = None
	if img is None:
		img = Image.new("RGBA", (size, size), color)
		d = ImageDraw.Draw(img)
		letter = _app_name(t)[:1].upper()
		try:
			font = ImageFont.truetype("DejaVuSans-Bold.ttf", int(size * 0.5))
		except Exception:
			font = ImageFont.load_default(size=int(size * 0.5))
		box = d.textbbox((0, 0), letter, font=font)
		d.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]), letter, font=font, fill="white")
	buf = io.BytesIO()
	img.convert("RGB").save(buf, "PNG")
	return _response(buf.getvalue(), "image/png", "public, max-age=3600")


def _sw_version() -> str:
	"""Changes when the app, the theme or the built assets change, so phones pick up a fresh cache."""
	import butterfly_core

	v = versions.live_theme_version()
	try:
		build = frappe.utils.get_build_version()
	except Exception:
		build = ""
	src = "|".join([getattr(butterfly_core, "__version__", ""), str(v.name if v else ""), str(build),
		str((Path(__file__).parent / "sw.js").stat().st_mtime)])
	return hashlib.sha1(src.encode()).hexdigest()[:10]


@frappe.whitelist(allow_guest=True, methods=["GET"])
def sw():
	"""The offline worker. Served from /api/method, so it says it may control the whole site."""
	body = (Path(__file__).parent / "sw.js").read_text(encoding="utf-8").replace("__VERSION__", _sw_version())
	resp = _response(body, "application/javascript")
	resp.headers["Service-Worker-Allowed"] = "/"
	return resp


@frappe.whitelist(allow_guest=True, methods=["GET"])
def offline():
	"""The page shown when the phone has no connection."""
	t = _tokens()
	color = frappe.utils.escape_html(t.get("primary_color") or DEFAULT_COLOR)
	name = frappe.utils.escape_html(_app_name())
	html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="theme-color" content="{color}">
<title>{name}: offline</title><style>
body{{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#f6f8f7;color:#16202a}}
header{{background:{color};color:#fff;padding:18px 20px;font-weight:700;font-size:18px}}
main{{padding:48px 24px;text-align:center}}h1{{font-size:22px;margin:0 0 8px}}p{{color:#5b6672;margin:0 0 24px}}
button{{background:{color};color:#fff;border:0;border-radius:12px;height:46px;padding:0 28px;font-size:15px;font-weight:600}}
</style></head><body><header>{name}</header><main><h1>You're offline</h1>
<p>Check your connection. Nothing you saved is lost; records only load when you're online.</p>
<button onclick="location.reload()">Try again</button></main></body></html>"""
	return _response(html, "text/html")


# ---- web push ---------------------------------------------------------------------------------

def _b64url(b: bytes) -> str:
	return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def ensure_vapid_keys() -> str:
	"""Create the site's VAPID key pair once (bench execute), kept in site_config.json; returns the public key."""
	from cryptography.hazmat.primitives import serialization
	from cryptography.hazmat.primitives.asymmetric import ec
	from frappe.installer import update_site_config

	if frappe.conf.get("bfx_vapid_private_key") and frappe.conf.get("bfx_vapid_public_key"):
		return frappe.conf.bfx_vapid_public_key
	key = ec.generate_private_key(ec.SECP256R1())
	pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
	pub = _b64url(key.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint))
	update_site_config("bfx_vapid_private_key", pem)
	update_site_config("bfx_vapid_public_key", pub)
	frappe.conf.bfx_vapid_private_key, frappe.conf.bfx_vapid_public_key = pem, pub
	return pub


def push_ready() -> bool:
	"""Keys in site config, and UI Theme "Push notifications" on (default on when the theme has no value yet)."""
	t = _tokens()
	on = not t.get("push_enabled") or common.is_on(t, "push_enabled")
	return bool(on and frappe.conf.get("bfx_vapid_private_key") and frappe.conf.get("bfx_vapid_public_key"))


@frappe.whitelist(methods=["GET", "POST"])
def push_config():
	return {"enabled": push_ready(), "public_key": frappe.conf.get("bfx_vapid_public_key") or ""}


@frappe.whitelist(methods=["POST"])
def subscribe(subscription, device: str | None = None):
	"""Remember this browser for the signed-in user (one row per endpoint)."""
	sub = json.loads(subscription) if isinstance(subscription, str) else subscription
	endpoint = (sub or {}).get("endpoint")
	keys = (sub or {}).get("keys") or {}
	if not endpoint or not str(endpoint).startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
		frappe.throw(_("This browser sent an incomplete subscription."))
	user = frappe.session.user
	if user == "Guest":
		frappe.throw(_("Sign in first."), frappe.PermissionError)
	for name in frappe.get_all("Push Subscription", filters={"endpoint": endpoint}, pluck="name"):
		frappe.delete_doc("Push Subscription", name, ignore_permissions=True)
	frappe.get_doc({"doctype": "Push Subscription", "user": user, "endpoint": endpoint, "p256dh": keys["p256dh"],
		"auth": keys["auth"], "device": (device or "")[:140]}).insert(ignore_permissions=True)
	return {"ok": True}


@frappe.whitelist(methods=["POST"])
def unsubscribe(endpoint: str):
	for name in frappe.get_all("Push Subscription", filters={"endpoint": endpoint, "user": frappe.session.user}, pluck="name"):
		frappe.delete_doc("Push Subscription", name, ignore_permissions=True)
	return {"ok": True}


def _url_for(log) -> str:
	"""The page an alert opens: always a path on this site, as the service worker only opens those."""
	link = (log.get("link") or "").strip()
	if link:
		site = get_url().rstrip("/")
		if link.startswith(site + "/"):
			link = link[len(site):]
		return link if link.startswith("/") and not link.startswith("//") else "/desk"
	if log.get("document_type") and log.get("document_name"):
		return "/desk/" + frappe.scrub(log.document_type).replace("_", "-") + "/" + quote(str(log.document_name), safe="")
	return "/desk"


def on_notification_log(doc, method=None):
	"""doc_events: every bell notification also goes to the user's phones, after the save commits."""
	if not push_ready() or not doc.get("for_user"):
		return
	if not frappe.db.exists("Push Subscription", {"user": doc.for_user}):
		return
	payload = {
		"title": strip_html(doc.subject or "")[:120] or _app_name(),
		"body": strip_html(doc.email_content or "")[:240],
		"url": _url_for(doc),
		"tag": doc.name,
		"icon": "/api/method/butterfly_core.ui.pwa.icon?size=192",
	}
	frappe.enqueue("butterfly_core.ui.pwa.send_to_user", user=doc.for_user, payload=payload, queue="short",
		enqueue_after_commit=True)


def send_to_user(user: str, payload: dict) -> int:
	"""Send one push to each of the user's subscriptions; forget the ones the push service says are gone."""
	from py_vapid import Vapid01
	from pywebpush import WebPushException, webpush

	if not push_ready():
		return 0
	vapid = Vapid01.from_pem(frappe.conf.bfx_vapid_private_key.encode())
	claims = {"sub": "mailto:" + (frappe.conf.get("bfx_vapid_contact") or "admin@" + (frappe.local.site or "localhost"))}
	sent = 0
	for s in frappe.get_all("Push Subscription", filters={"user": user}, fields=["name", "endpoint", "p256dh", "auth"]):
		try:
			webpush({"endpoint": s.endpoint, "keys": {"p256dh": s.p256dh, "auth": s.auth}}, json.dumps(payload),
				vapid_private_key=vapid, vapid_claims=dict(claims), ttl=3600, timeout=10)
			sent += 1
		except WebPushException as e:
			code = getattr(getattr(e, "response", None), "status_code", None)
			if code in (404, 410):
				frappe.delete_doc("Push Subscription", s.name, ignore_permissions=True)
			else:
				frappe.db.set_value("Push Subscription", s.name, "last_error", str(e)[:500])
	frappe.db.commit()
	return sent


@frappe.whitelist(methods=["POST"])
def send_test():
	"""Lets a user check their phone: sends one push to themself."""
	if not push_ready():
		frappe.throw(_("Push notifications aren't set up on this site yet."))
	return {"sent": send_to_user(frappe.session.user, {"title": _("Notifications are on"),
		"body": _("You'll get alerts here for assignments, mentions and approvals."), "url": "/desk",
		"icon": "/api/method/butterfly_core.ui.pwa.icon?size=192"})}
