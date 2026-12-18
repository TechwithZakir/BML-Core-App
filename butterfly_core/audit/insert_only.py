"""Base controller for protected record types: insert once, never edit, never delete.
Corrections are new reversal records (Nongor A19, Sommoti M20)."""

import frappe
from frappe import _
from frappe.model.document import Document

from . import chain as chain_mod


class InsertOnlyDocument(Document):
	chain: str = ""  # set by each subclass; one chain per record type

	def db_insert(self, *args, **kwargs):
		# The last moment before the row is written: the name and every field are final.
		chain_mod.stamp(self)
		return super().db_insert(*args, **kwargs)

	def _refuse(self):
		frappe.throw(_("{0} records are insert-only. Record a reversal instead of editing.").format(_(self.doctype)),
			frappe.PermissionError, title=_("Not allowed"))

	def save(self, *args, **kwargs):
		if not self.is_new():
			self._refuse()
		return super().save(*args, **kwargs)

	def db_update(self, *args, **kwargs):
		if self.is_new():
			return self.db_insert(*args, **kwargs)
		self._refuse()

	def on_trash(self):
		self._refuse()

	def add_comment(self, *args, **kwargs):  # comments, likes and tags would UPDATE the row
		self._refuse()
