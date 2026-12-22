### Theme for every DocType's form and list

*(For SDD section 9, after "Where defaults live".)*

butterfly_core holds only the theme and its settings. No DocType, module or page moves into it. Each DocType stays in its own app and module, at the address Frappe gives it, such as /desk/stock/material-request/new or /desk/nongor/nongor-lc. The live theme restyles those pages in place.

- Every DocType's form and list follow the live theme by default, with no work for each DocType or page.
- Shell: a white rail, sidebar and top bar. The active item sits on a soft tint of the theme colour, and the page title is large and dark.
- Form:
  - a header card with the title and a status pill, plus a step bar for submittable DocTypes;
  - fields in rounded section cards, in two columns even when the DocType has no Column Breaks;
  - recent records in the side panel;
  - a sticky bar with Save, Submit, Cancel or Amend, which calls the form's own actions.
- List:
  - KPI cards, each with this week against last week and a 14-day trend line;
  - filter pills, one for each status (or for draft, submitted and cancelled), with counts;
  - a light table header, status pills, and a link to the report view.
- Sign-in page: the left half shows the theme colour and logo, and the sign-in card sits on the right.
- How it is applied:
  - hooks.app_include_css serves the Desk theme CSS;
  - hooks.app_include_js serves the Desk script;
  - hooks.web_include_css serves the sign-in page CSS;
  - boot_session passes the theme settings to the browser.
  - Validation, permissions and workflows stay Frappe's own.
- Colours, font and radius come from the UI Theme record. The deep green is only the default value.
- Opt-out: the theme page "ui-theme" has a list called "DocTypes that keep the stock look", which is empty by default. A DocType listed there keeps Frappe's stock form and list. The list is part of the UI Theme record, so it follows the same four-eyes publish and release path.
- Custom screens at /desk/ui/<screen> are only for pages a DocType form cannot express, such as dashboards. They never replace a DocType's own form or list.
