app_name = "butterfly_core"
app_title = "Butterfly Core"
app_publisher = "Butterfly Group"
app_description = "Insert-only audit records, hash chain, locked copy and replay for Butterfly Frappe apps"
app_email = "dev@butterfly.example"
app_license = "Proprietary"

# Every app lists its insert-only DocTypes here; butterfly_core installs the triggers.
insert_only_doctypes = []

after_migrate = ["butterfly_core.audit.triggers.install"]

scheduler_events = {
	"cron": {
		"0 2 * * *": ["butterfly_core.audit.nightly.run"],  # 02:00; System Settings time zone is Asia/Dhaka
	}
}

after_install = "butterfly_core.setup.after_install"
