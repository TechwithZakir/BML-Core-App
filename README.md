# Butterfly Core
Shared Frappe app installed on every Butterfly site (Nongor, Sommoti and later apps).
It holds the insert-only audit protections required by Sommoti M20 and Nongor A19.

## UI template engine (SDD section 9, page P00)

Every screen is a UI Screen record shipped from code and editable in the sandbox only.

* Screens live in `<app>/ui/screens/<screen>/` (`screen.json`, `screen.html`, `screen.js`, `screen.css`);
  an app declares its folders with the hook `ui_screens = ["<app>/ui/screens"]`.
* `bench migrate` syncs them (`butterfly_core.ui.sync`): new or unchanged-by-admin screens publish a code
  version; screens with an override keep it and show "code is newer" in the editor.
* Open a screen at `/desk/ui/<screen>` (Desk) or `/ui/<screen>` (full screen); `/desk/ui` and `/ui` open `home`.
* Editor: `/desk/ui/ui-admin`; site theme: `/desk/ui/ui-theme`. A UI Admin edits, a different UI Publisher publishes.
  Every publish, revert and reset writes a UI Screen Version / UI Theme Version row on the audit chain.
* `site_config.json`: `ui_edit_mode` = `sandbox` (default) or `locked` (production: no editing, editor hidden,
  nightly drift check compares live screens and theme with the released files); `bml_site_role` picks the
  theme folder `butterfly_core/ui/theme/<role>/` (falls back to `default`).
* Sandbox to Git: `bench --site <sandbox> export-ui-screens --app <app> [--screen <name>]` and
  `bench --site <sandbox> export-ui-theme`, then commit through the usual pull request.
* Tests: `bench --site <site> run-tests --app butterfly_core --module butterfly_core.tests.test_ui_screens`.
