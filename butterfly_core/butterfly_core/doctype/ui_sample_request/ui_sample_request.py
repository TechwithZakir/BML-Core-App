# Copyright (c) 2026, Butterfly Group.
"""Sample DocType behind the sample-request UI screen. The server checks here mirror the screen's
client checks, so a request saved from the Desk form or the API obeys the same rules."""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import flt, getdate, today


class UISampleRequest(Document):
	def validate(self):
		if not self.requested_by:
			self.requested_by = frappe.session.user
		if flt(self.amount) < 0:
			frappe.throw(_("Amount can't be negative."), title=_("Check the amount"))
		if self.request_type == "Purchase" and not flt(self.amount):
			frappe.throw(_("A purchase request needs an amount."), title=_("Check the amount"))
		if self.needed_by and self.docstatus == 0 and getdate(self.needed_by) < getdate(today()):
			frappe.throw(_("Needed by can't be in the past."), title=_("Check the date"))
		if self.docstatus == 0:
			self.status = "Draft"

	def on_submit(self):
		self.db_set("status", "Submitted")

	def on_cancel(self):
		self.db_set("status", "Cancelled")
