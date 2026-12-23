"""UI template engine (SDD section 9, Appendix B P00): sync, roles, four eyes, versions on the audit
chain, locked production mode, revert, reset to code, theme, export and the drift check.

Run: bench --site <dev site> run-tests --app butterfly_core --module butterfly_core.tests.test_ui_screens
The insert-only triggers must be installed (bench migrate does that).
"""

import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase

from butterfly_core import setup
from butterfly_core.audit import chain, triggers
from butterfly_core.ui import api, common, drift, export, sync, versions

ADMIN = "ui-admin@bfx.test"      # UI Admin + UI Publisher + viewer role
PUB = "ui-publisher@bfx.test"    # UI Publisher only
PLAIN = "ui-plain@bfx.test"      # no UI roles
VIEWER = "UI Test Viewer"


def make_user(email, roles):
	if frappe.db.exists("User", email):
		return
	frappe.get_doc({"doctype": "User", "email": email, "first_name": email.split("@")[0], "send_welcome_email": 0,
		"roles": [{"role": r} for r in roles]}).insert(ignore_permissions=True)


def write_screen(base: Path, name: str, html="<p>v1</p>", js="return {};", css=".t{color:red}", config=None,
		roles=(VIEWER,), sandbox_only=False):
	d = base / name
	d.mkdir(parents=True, exist_ok=True)
	spec = {"title": f"Test {name}", "title_bn": "পরীক্ষা", "host": "both", "roles": list(roles),
		"config": config if config is not None else {"labels_en": {"hi": "Hello"}, "tile": {"group": "Test", "order": 1}}}
	if sandbox_only:
		spec["sandbox_only"] = True
	(d / "screen.json").write_text(json.dumps(spec), encoding="utf-8")
	(d / "screen.html").write_text(html, encoding="utf-8")
	(d / "screen.js").write_text(js, encoding="utf-8")
	(d / "screen.css").write_text(css, encoding="utf-8")
	return d


def write_theme(base: Path, primary="#123456", css="body{margin:0}"):
	base.mkdir(parents=True, exist_ok=True)
	tokens = {k: "" for k in common.THEME_TOKENS}
	tokens.update(primary_color=primary, font_family="Inter, sans-serif", radius="6px")
	(base / "theme.json").write_text(json.dumps(tokens), encoding="utf-8")
	(base / "theme.css").write_text(css, encoding="utf-8")
	return base


def as_user(user):
	frappe.set_user(user)


class TestUIScreens(IntegrationTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		setup.ensure_roles()
		if not frappe.db.exists("Role", VIEWER):
			frappe.get_doc({"doctype": "Role", "role_name": VIEWER, "desk_access": 1}).insert(ignore_permissions=True)
		make_user(ADMIN, [common.UI_ADMIN, common.UI_PUBLISHER, VIEWER])
		make_user(PUB, [common.UI_PUBLISHER])
		make_user(PLAIN, ["Blogger"] if frappe.db.exists("Role", "Blogger") else [])
		cls.tmp = Path(tempfile.mkdtemp(prefix="bfx-ui-"))
		# Screen versions are insert-only, so each run uses fresh screen names to start again at version 1.
		cls.run_id = frappe.generate_hash(length=4)

	@classmethod
	def tearDownClass(cls):
		frappe.set_user("Administrator")
		shutil.rmtree(cls.tmp, ignore_errors=True)
		super().tearDownClass()

	def setUp(self):
		frappe.set_user("Administrator")
		self.screens_dir = self.tmp / "screens" / self._testMethodName
		self.screens_dir.mkdir(parents=True, exist_ok=True)
		self.name = "bfx-" + self.run_id + "-" + self._testMethodName.replace("_", "-")[5:35]
		write_screen(self.screens_dir, self.name)
		self._patches = [
			patch.dict(frappe.local.conf, {"ui_edit_mode": "sandbox"}),
			patch.object(sync, "screen_dirs", return_value=[("butterfly_core", self.screens_dir)]),
		]
		for p in self._patches:
			p.start()
		self.assertEqual(sync.sync_screens()[self.name], "created")

	def tearDown(self):
		for p in reversed(self._patches):
			p.stop()
		frappe.flags.ui_release_sync = False
		frappe.set_user("Administrator")

	def fresh_theme(self, name):
		# Start each theme test from a code theme (an override left on the sandbox would keep its own).
		folder = write_theme(self.tmp / "theme" / name)
		frappe.db.set_single_value(common.THEME, "override", 0)
		sync.sync_theme(folder)
		return folder

	def lock(self):
		p = patch.dict(frappe.local.conf, {"ui_edit_mode": "locked"})
		p.start()
		self.addCleanup(p.stop)

	def edit_and_publish(self, html):
		as_user(ADMIN)
		api.save_draft(self.name, html=html)
		as_user(PUB)
		r = api.publish(self.name, "test change")
		as_user("Administrator")
		return r

	# 1 ---------------------------------------------------------------------------------------
	def test_01_migrate_with_new_screen_creates_version_1_from_code(self):
		doc = frappe.get_doc(common.SCREEN, self.name)
		self.assertEqual(doc.live_version, 1)
		self.assertEqual(doc.owner_app, "butterfly_core")
		self.assertEqual([r.role for r in doc.roles], [VIEWER])
		v = versions.live_screen_version(self.name)
		self.assertEqual((v.version_no, v.source), (1, "code"))
		self.assertEqual(v.sha256, doc.code_hash)
		self.assertTrue(v.row_hash and v.locked_ref)
		self.assertEqual(sync.sync_screens()[self.name], "unchanged")  # second migrate: nothing new

	# 2 ---------------------------------------------------------------------------------------
	def test_02_user_without_role_gets_permission_error(self):
		as_user(PLAIN)
		with self.assertRaises(frappe.PermissionError):
			api.get_screen(self.name)
		as_user(ADMIN)
		s = api.get_screen(self.name)
		self.assertEqual((s["version_no"], s["template_html"]), (1, "<p>v1</p>"))
		self.assertEqual(s["config"]["labels_en"]["hi"], "Hello")
		as_user("Guest")
		with self.assertRaises(frappe.PermissionError):
			api.get_screen(self.name)
		as_user("Administrator")
		frappe.db.set_value(common.SCREEN, self.name, "enabled", 0)
		as_user(ADMIN)
		with self.assertRaises(frappe.PermissionError):
			api.get_screen(self.name)

	def test_02b_my_screens_lists_only_screens_the_user_may_open(self):
		as_user(ADMIN)
		self.assertIn(self.name, [t["screen"] for t in api.my_screens()])
		as_user(PLAIN)
		self.assertNotIn(self.name, [t["screen"] for t in api.my_screens()])

	# 3 ---------------------------------------------------------------------------------------
	def test_03_four_eyes_publish_writes_version_2_with_hash(self):
		as_user(ADMIN)
		r = api.save_draft(self.name, html="<p>v2</p>")
		self.assertEqual(r["draft_dirty"], 1)
		self.assertEqual(api.preview(self.name)["template_html"], "<p>v2</p>")
		self.assertEqual(api.get_screen(self.name)["template_html"], "<p>v1</p>")  # live unchanged until publish
		with self.assertRaises(frappe.PermissionError):
			api.publish(self.name, "my own change")  # same person
		as_user(PLAIN)
		with self.assertRaises(frappe.PermissionError):
			api.preview(self.name)
		as_user(PUB)
		r = api.publish(self.name, "reviewed")
		self.assertEqual((r["version_no"], r["source"]), (2, "override"))
		v = versions.live_screen_version(self.name)
		self.assertEqual(v.sha256, common.screen_hash("<p>v2</p>", "return {};", ".t{color:red}", v.config_json))
		self.assertEqual(v.published_by, PUB)
		doc = frappe.get_doc(common.SCREEN, self.name)
		self.assertEqual((doc.live_version, doc.override, doc.draft_dirty), (2, 1, 0))
		with self.assertRaises(frappe.ValidationError):
			api.publish(self.name, "again")  # nothing to publish
		self.assertTrue(chain.verify("ui_screen_version")["ok"])

	# 4 ---------------------------------------------------------------------------------------
	def test_04_version_rows_cannot_be_updated_or_deleted(self):
		missing = triggers.missing()
		self.assertNotIn(common.SCREEN_VERSION, missing, "run bench migrate to install the insert-only triggers")
		self.assertNotIn(common.THEME_VERSION, missing)
		v = versions.live_screen_version(self.name)
		with self.assertRaises(Exception) as e:
			frappe.db.sql(f"update `tab{common.SCREEN_VERSION}` set script='alert(1)' where name=%s", v.name)
		self.assertIn("BFX-INSERT-ONLY", str(e.exception))
		with self.assertRaises(Exception):
			frappe.db.sql(f"delete from `tab{common.SCREEN_VERSION}` where name=%s", v.name)
		with self.assertRaises(frappe.PermissionError):
			v.change_note = "edited"
			v.save(ignore_permissions=True)
		self.assertTrue(chain.verify("ui_screen_version")["ok"])

	# 5 ---------------------------------------------------------------------------------------
	def test_05_broken_script_is_isolated_to_its_screen(self):
		as_user(ADMIN)
		api.save_draft(self.name, script="return {;")  # syntax error: the loader shows the error panel
		as_user(PUB)
		api.publish(self.name, "broken on purpose")
		as_user(ADMIN)
		self.assertEqual(api.get_screen(self.name)["script"], "return {;")
		other = "bfx-other-" + self.name[-10:]
		write_screen(self.screens_dir, other)
		as_user("Administrator")
		sync.sync_screens()
		as_user(ADMIN)
		self.assertEqual(api.get_screen(other)["script"], "return {};")  # other screens still load

	# 6 ---------------------------------------------------------------------------------------
	def test_06_locked_mode_refuses_every_write_and_hides_sandbox_screens(self):
		admin_screen = "bfx-sbx-" + self.name[-10:]
		write_screen(self.screens_dir, admin_screen, roles=(common.UI_ADMIN,), sandbox_only=True)
		sync.sync_screens()
		as_user(ADMIN)
		self.assertTrue(api.get_screen(admin_screen))
		self.lock()
		for call in (
			lambda: api.save_draft(self.name, html="<p>x</p>"),
			lambda: api.publish(self.name, "x"),
			lambda: api.revert(self.name, 1),
			lambda: api.reset_to_code(self.name),
			lambda: api.save_theme_draft({"primary_color": "#000000"}),
			lambda: api.publish_theme("x"),
			lambda: api.reset_theme_to_code(),
			lambda: api.get_screen(admin_screen),
			lambda: api.list_screens(),
			lambda: api.get_screen(self.name, draft=1),
		):
			with self.assertRaises(frappe.PermissionError):
				call()
		if frappe.db.exists(common.SCREEN, "ui-admin"):
			with self.assertRaises(frappe.PermissionError):
				api.get_screen("ui-admin")
		as_user("Administrator")
		doc = frappe.get_doc(common.SCREEN, self.name)
		doc.template_html = "<p>direct</p>"
		with self.assertRaises(frappe.PermissionError):
			doc.save()
		self.assertNotIn(admin_screen, [t["screen"] for t in api.my_screens()])
		self.assertEqual(api.get_screen(self.name)["version_no"], 1)  # reading still works

	def test_06b_release_sync_on_locked_site_replaces_an_override_with_the_released_files(self):
		self.edit_and_publish("<p>sandbox override</p>")
		self.lock()
		frappe.flags.ui_release_sync = True
		self.assertEqual(sync.sync_screens()[self.name], "published")
		frappe.flags.ui_release_sync = False
		v = versions.live_screen_version(self.name)
		self.assertEqual((v.version_no, v.source, v.template_html), (3, "code", "<p>v1</p>"))

	# 7 ---------------------------------------------------------------------------------------
	def test_07_code_change_after_override_flags_code_newer_and_reset_publishes_code(self):
		self.edit_and_publish("<p>override</p>")
		write_screen(self.screens_dir, self.name, html="<p>code v2</p>")
		self.assertEqual(sync.sync_screens()[self.name], "code-newer")
		doc = frappe.get_doc(common.SCREEN, self.name)
		self.assertEqual((doc.code_newer, doc.override, doc.live_version), (1, 1, 2))
		as_user(ADMIN)
		self.assertEqual(api.get_screen(self.name)["template_html"], "<p>override</p>")  # override stays live
		self.assertTrue(next(s for s in api.list_screens()["screens"] if s.name == self.name).code_newer)
		as_user(PUB)
		r = api.reset_to_code(self.name)
		self.assertEqual((r["version_no"], r["source"]), (3, "code"))
		doc = frappe.get_doc(common.SCREEN, self.name)
		self.assertEqual((doc.code_newer, doc.override, doc.draft_dirty), (0, 0, 0))
		self.assertEqual(versions.live_screen_version(self.name).template_html, "<p>code v2</p>")

	def test_07b_code_change_without_override_is_published(self):
		write_screen(self.screens_dir, self.name, html="<p>code v2</p>")
		self.assertEqual(sync.sync_screens()[self.name], "published")
		v = versions.live_screen_version(self.name)
		self.assertEqual((v.version_no, v.source, v.template_html), (2, "code", "<p>code v2</p>"))

	# 8 ---------------------------------------------------------------------------------------
	def test_08_revert_to_version_1_writes_version_3(self):
		self.edit_and_publish("<p>v2</p>")
		as_user(PLAIN)
		with self.assertRaises(frappe.PermissionError):
			api.revert(self.name, 1)
		as_user(PUB)
		r = api.revert(self.name, 1)
		self.assertEqual((r["version_no"], r["source"]), (3, "revert"))
		v1 = versions.live_screen_version(self.name, 1)
		v3 = versions.live_screen_version(self.name, 3)
		self.assertEqual(v3.sha256, v1.sha256)
		self.assertEqual(v3.template_html, "<p>v1</p>")
		self.assertEqual([h["version_no"] for h in api.history(self.name)], [3, 2, 1])
		self.assertTrue(chain.verify("ui_screen_version")["ok"])

	# Theme -----------------------------------------------------------------------------------
	def test_09_theme_sync_four_eyes_publish_and_css_variables(self):
		self.fresh_theme(self._testMethodName)
		as_user(ADMIN)
		th = api.get_theme()
		self.assertIn("--ui-primary: #123456;", th["css"])
		self.assertIn("body{margin:0}", th["css"])
		api.save_theme_draft(json.dumps({"primary_color": "#abcdef"}), "body{margin:1px}")
		self.assertIn("--ui-primary: #abcdef;", api.get_theme(draft=1)["css"])
		self.assertIn("--ui-primary: #123456;", api.get_theme()["css"])  # live unchanged
		with self.assertRaises(frappe.PermissionError):
			api.publish_theme("my own change")
		as_user(PUB)
		r = api.publish_theme("new primary")
		self.assertEqual(r["source"], "override")
		self.assertIn("--ui-primary: #abcdef;", api.get_theme()["css"])
		self.assertTrue(chain.verify("ui_theme_version")["ok"])
		r2 = api.revert_theme(r["version_no"] - 1)
		self.assertEqual(r2["source"], "revert")
		self.assertIn("--ui-primary: #123456;", api.get_theme()["css"])

	def test_09b_theme_css_tokens_cannot_break_out_of_the_rule(self):
		css = common.theme_css({"primary_color": "red;} body{display:none", "logo": 'x") ; }'}, "")
		self.assertNotIn("}", css.split("\n", 1)[1].rsplit("}", 1)[0])

	# Export ----------------------------------------------------------------------------------
	def test_10_export_writes_live_screen_and_theme_back_to_files(self):
		self.edit_and_publish("<p>exported</p>")
		out = self.tmp / "export" / self._testMethodName
		self.assertEqual(export.export_screens("butterfly_core", self.name, root=out), [self.name])
		folder = out / self.name
		self.assertEqual((folder / "screen.html").read_text(encoding="utf-8"), "<p>exported</p>")
		meta = json.loads((folder / "version.json").read_text(encoding="utf-8"))
		live = versions.live_screen_version(self.name)
		self.assertEqual((meta["version_no"], meta["sha256"], meta["published_by"], meta["change_note"]),
			(live.version_no, live.sha256, PUB, "test change"))
		self.assertEqual(sync.read_screen("butterfly_core", folder)["code_hash"], live.sha256)  # files == live

		self.fresh_theme(self._testMethodName)
		theme_out = export.export_theme(root=out / "theme")
		meta = json.loads((Path(theme_out) / "version.json").read_text(encoding="utf-8"))
		self.assertEqual(sync.read_theme(Path(theme_out))["code_hash"], meta["sha256"])
		self.assertEqual(Path(theme_out).name, common.site_role())

	# 9 Drift ---------------------------------------------------------------------------------
	def test_11_drift_check_on_production_reports_screens_and_theme_that_differ(self):
		theme_folder = self.fresh_theme(self._testMethodName)
		with patch.object(sync, "theme_dir", return_value=theme_folder):
			self.lock()
			self.assertFalse([f for f in drift.check() if self.name in f or f.startswith("UI theme")])
			frappe.db.set_value(common.SCREEN, self.name, "template_html", "<p>changed in the database</p>")
			frappe.db.set_single_value(common.THEME, "primary_color", "#ff0000")
			found = drift.check()
		self.assertTrue(any(self.name in f and "working copy" in f for f in found), found)
		self.assertTrue(any(f.startswith("UI theme") for f in found), found)
		with patch.object(sync, "theme_dir", return_value=theme_folder):
			from butterfly_core.audit import nightly

			self.assertTrue(any(self.name in f for f in nightly.drift()))

	def test_12_desk_css_maps_the_live_theme_onto_frappe_variables(self):
		self.fresh_theme(self._testMethodName)
		r = api.desk_theme_css()
		css = r.get_data(as_text=True)
		self.assertEqual(r.mimetype, "text/css")
		self.assertIn("--primary: #123456;", css)
		self.assertIn("--navbar-bg: #ffffff;", css)
		self.assertIn("--font-stack: Inter, sans-serif;", css)
		self.assertIn('[data-theme="light"]', css)
		self.assertIn(".form-layout .form-section.card-section.visible-section", css)
		self.assertIn("--control-bg: #ffffff;", css)

	def test_13_sample_request_screen_ships_and_its_form_matches_the_doctype(self):
		path = Path(frappe.get_app_path("butterfly_core")) / "ui" / "screens" / "sample-request" / "screen.json"
		cfg = json.loads(path.read_text(encoding="utf-8"))["config"]
		meta = frappe.get_meta(cfg["doctype"])
		self.assertTrue(meta.is_submittable)
		for sec in cfg["sections"]:
			for f in sec["fields"]:
				self.assertTrue(meta.get_field(f["fieldname"]), f["fieldname"])
				if f.get("reqd"):
					self.assertTrue(meta.get_field(f["fieldname"]).reqd, f["fieldname"])

	def test_14_sample_request_server_checks_and_submit(self):
		from frappe.utils import add_days, today
		base = {"doctype": "UI Sample Request", "request_title": "Laptop", "request_type": "Purchase",
			"needed_by": add_days(today(), 3), "justification": "New analyst", "amount": 0}
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(dict(base)).insert()
		with self.assertRaises(frappe.ValidationError):
			frappe.get_doc(dict(base, amount=100, needed_by=add_days(today(), -1))).insert()
		doc = frappe.get_doc(dict(base, amount=125000)).insert()
		self.assertEqual(doc.status, "Draft")
		self.assertEqual(doc.requested_by, frappe.session.user)
		doc.submit()
		self.assertEqual(frappe.db.get_value("UI Sample Request", doc.name, "status"), "Submitted")

	def test_15_every_doctype_gets_the_design_except_those_the_theme_excludes(self):
		self.assertEqual(common.layout_exclude({"layout_exclude": "ToDo\n UI Sample Request ,ToDo\n\nNo Such DocType"}),
			["ToDo", "UI Sample Request", "No Such DocType"])
		with patch.object(versions, "live_theme_version", return_value=frappe._dict(
				theme_json=json.dumps({"layout_exclude": "ToDo\nNo Such DocType"}))):
			# Unknown DocTypes are left out.
			self.assertEqual(api.layout_exclude(), ["ToDo"])
			boot = frappe._dict()
			api.boot_session(boot)
			self.assertEqual(boot.bfx_layout["exclude"], ["ToDo"])
		css = common.desk_css({"primary_color": "#123456"})
		self.assertIn('html[data-theme="light"] body.bfx-layout .bfx-list-bar', css)
		self.assertIn("body.bfx-layout .bfx-form-head", css)
		# Link lists sit above the sticky Save bar (z-index 4) and the v16 rows (div role=option) get the highlight.
		self.assertIn("html[data-theme] .awesomplete > ul { z-index: 1040 !important;", css)
		self.assertIn('html[data-theme] .awesomplete > ul > :is(li, [role="option"])[aria-selected="true"]', css)
		self.assertIn("ul.bfx-ac-up", css)
		self.assertIn("function keyboard_lists()", api.desk_js().get_data(as_text=True))
		login = common.login_css({"primary_color": "#123456"})
		self.assertIn('body[data-path="login"]', login)
		self.assertIn("--bfx-p: #123456;", login)

	def test_16_installable_app_and_authenticator_setup(self):
		from butterfly_core.ui import mfa, pwa

		m = json.loads(pwa.manifest().get_data())
		self.assertEqual(m["start_url"], "/desk")
		self.assertEqual(m["display"], "standalone")
		self.assertTrue(m["theme_color"].startswith("#"))
		self.assertEqual(pwa.icon(192).mimetype, "image/png")
		resp = pwa.sw()
		self.assertEqual(resp.headers["Service-Worker-Allowed"], "/")
		self.assertNotIn("__VERSION__", resp.get_data(as_text=True))
		self.assertIn("You're offline", pwa.offline().get_data(as_text=True))
		frappe.set_user("Administrator")
		# Frappe's OTP secret helper commits; keep this test inside the test transaction.
		with patch.object(frappe.db, "commit"):
			r = mfa.setup()
		self.assertTrue(r["qr_svg"] and r["secret"])
		self.assertRaises(frappe.ValidationError, mfa.confirm, "000000x")
		import pyotp

		with patch.object(frappe.db, "commit"):
			self.assertTrue(mfa.confirm(pyotp.TOTP(r["secret"]).now())["enrolled"])

	def test_18_alert_tap_opens_the_record(self):
		from frappe.utils import get_url

		from butterfly_core.ui import api, pwa

		log = frappe._dict
		self.assertEqual(pwa._url_for(log(document_type="Sales Invoice", document_name="ACC-SINV-2026-00001")),
			"/desk/sales-invoice/ACC-SINV-2026-00001")
		self.assertEqual(pwa._url_for(log(document_type="ToDo", document_name="a/b c")), "/desk/todo/a%2Fb%20c")
		self.assertEqual(pwa._url_for(log(link="/desk/todo/x")), "/desk/todo/x")
		self.assertEqual(pwa._url_for(log(link=get_url() + "/desk/todo/x")), "/desk/todo/x")
		for bad in ("https://evil.example/desk", "//evil.example/desk", "javascript:alert(1)"):
			self.assertEqual(pwa._url_for(log(link=bad)), "/desk")
		self.assertEqual(pwa._url_for(log()), "/desk")
		# The worker brings an open app forward and tells it the address; it never relies on WindowClient.navigate,
		# which iOS lacks. A closed app gets the address through the cache as well as openWindow.
		sw = pwa.sw().get_data(as_text=True)
		self.assertNotIn(".navigate(", sw)
		for part in ('postMessage({ type: "bfx-open"', '"bfx-nav"', '"/__bfx_open"', "openWindow(new URL(url, self.location.origin)"):
			self.assertIn(part, sw)
		js = api.desk_js().get_data(as_text=True)
		for part in ('"bfx-open"', 'caches.open("bfx-nav")', "frappe.router.push_state(url)"):
			self.assertIn(part, js)

	def test_17_app_settings_live_in_the_theme(self):
		from butterfly_core.ui import common, mfa

		self.assertTrue(common.is_on({"x": "On"}, "x"))
		self.assertFalse(common.is_on({"x": "Off"}, "x"))
		self.assertEqual(common.lines_of({"r": "All\nSystem Manager"}, "r"), ["All", "System Manager"])
		for k in ("app_name", "pwa_enabled", "push_enabled", "mfa_enabled", "mfa_roles"):
			self.assertIn(k, common.THEME_TOKENS)
		before = frappe.db.get_single_value("System Settings", "enable_two_factor_auth")
		try:
			mfa.apply_from_theme({"mfa_enabled": "Off"})
			self.assertEqual(frappe.db.get_single_value("System Settings", "enable_two_factor_auth"), 0)
		finally:
			frappe.db.set_single_value("System Settings", "enable_two_factor_auth", before)
