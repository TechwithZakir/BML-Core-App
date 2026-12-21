# Copyright (c) 2026, Butterfly Group.

from frappe.model.document import Document

from butterfly_core.ui import common


class UITheme(Document):
	def validate(self):
		# Production (ui_edit_mode = locked): only the release sync may write the theme.
		common.refuse_if_locked()
