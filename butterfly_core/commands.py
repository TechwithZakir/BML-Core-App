"""bench commands of butterfly_core."""

import click
import frappe
from frappe.commands import get_site, pass_context


def _connect(context):
	site = get_site(context)
	frappe.init(site=site)
	frappe.connect()
	return site


@click.command("export-ui-screens")
@click.option("--app", required=True, help="App whose screens to export, e.g. sommoti")
@click.option("--screen", help="Only this screen")
@pass_context
def export_ui_screens(context, app, screen=None):
	"""Write each live UI Screen of an app to <app>/ui/screens/<screen>/ with version.json."""
	site = _connect(context)
	try:
		from butterfly_core.ui.export import export_screens

		done = export_screens(app, screen)
		click.echo(f"{site}: exported {len(done)} screen(s) of {app}: {', '.join(done) or '-'}")
	finally:
		frappe.destroy()


@click.command("export-ui-theme")
@pass_context
def export_ui_theme(context):
	"""Write the site's live UI Theme to butterfly_core/ui/theme/<bml_site_role>/ with version.json."""
	site = _connect(context)
	try:
		from butterfly_core.ui.export import export_theme

		click.echo(f"{site}: theme exported to {export_theme()}")
	finally:
		frappe.destroy()


commands = [export_ui_screens, export_ui_theme]
