app_name = "butterfly_core"
app_title = "Butterfly Core"
app_publisher = "Butterfly Group"
app_description = "Shared foundations for Butterfly Frappe apps: audit chain, UI template engine and theme"
app_email = "dev@butterfly.example"
app_license = "Proprietary"

# Every app lists its insert-only DocTypes here; butterfly_core installs the triggers.
insert_only_doctypes = ["UI Screen Version", "UI Theme Version"]

# UI template system (SDD section 9): screen folders this app ships; every app may declare its own.
ui_screens = ["butterfly_core/ui/screens"]

# Full-screen web app: /ui opens home, /ui/<screen> opens a screen (www/ui.py).
website_route_rules = [{"from_route": "/ui/<path:screen>", "to_route": "ui"}]

# The site UI Theme also styles Frappe Desk (served from the live theme version).
app_include_css = ["/api/method/butterfly_core.ui.api.desk_theme_css"]
app_include_js = ["/api/method/butterfly_core.ui.api.desk_js"]
web_include_css = ["/api/method/butterfly_core.ui.api.login_css"]
boot_session = "butterfly_core.ui.api.boot_session"

# Every bell notification also goes to the user's installed app (web push, ui/pwa).
doc_events = {"Notification Log": {"after_insert": "butterfly_core.ui.pwa.on_notification_log"}}

after_migrate = ["butterfly_core.audit.triggers.install", "butterfly_core.ui.sync.after_migrate"]

scheduler_events = {
	"cron": {
		"0 2 * * *": ["butterfly_core.audit.nightly.run"],  # 02:00; System Settings time zone is Asia/Dhaka
	}
}

after_install = "butterfly_core.setup.after_install"
