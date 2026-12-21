# Copyright (c) 2026, Butterfly Group.

from frappe.model.document import Document

from butterfly_core.ui import common


class UIScreen(Document):
	def validate(self):
		# Production (ui_edit_mode = locked): only the release sync may write screens.
		common.refuse_if_locked()
		common.parse_config(self.config_json)  # must be valid JSON

	def on_trash(self):
		common.refuse_if_locked()
