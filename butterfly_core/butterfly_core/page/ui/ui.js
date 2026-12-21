// Desk loader for UI Screens: /desk/ui/<screen>; /desk/ui alone opens the "home" screen.
// Each screen is a UI Screen record (template, script, style, config) served by
// butterfly_core.ui.api.get_screen, which also checks the user's roles. See SDD section 9.

{% include "butterfly_core/ui/loader/ui_engine.js" %}

const UI_LOADER = {
	home_screen: "home",
	// Frappe's own sidebar, hidden while a UI screen is open.
	frappe_sidebar: ".body-sidebar-container, .layout-side-section",
};

function ui_set_fullpage(on) {
	$(UI_LOADER.frappe_sidebar).toggle(!on);
	$("body").toggleClass("ui-fullpage", on);
}

if (!window.__ui_router_bound) {
	window.__ui_router_bound = true;
	frappe.router.on("change", () => ui_set_fullpage(frappe.get_route()[0] === "ui"));
}

// The screen in the address; /desk/ui alone opens home
function ui_screen_name() {
	return frappe.get_route().slice(1).join("/") || UI_LOADER.home_screen;
}

frappe.pages["ui"].on_page_load = function (wrapper) {
	wrapper.ui_state = { current: null, instance: null };
};

frappe.pages["ui"].on_page_show = function (wrapper) {
	ui_set_fullpage(true);
	const screen = ui_screen_name();
	const st = wrapper.ui_state;
	if (st.current === screen && st.instance) {
		if (typeof st.instance.refresh === "function") {
			try { st.instance.refresh(); } catch (e) { console.error(e); }
		}
		return;
	}
	ui_mount(wrapper, screen);
};

async function ui_mount(wrapper, screen) {
	const E = window.bfx_ui_engine;
	await E.load_common({ host: "desk" });
	E.destroy(wrapper.ui_state.instance);
	wrapper.ui_state = { current: screen, instance: null };
	$(wrapper).empty();
	if (ui_screen_name() !== screen) return;

	const page = frappe.ui.make_app_page({ parent: wrapper, title: screen, single_column: true });
	const main = $(page.main).get(0);
	const instance = await E.mount({
		wrapper, page, main, screen, host: "desk",
		is_current: () => ui_screen_name() === screen && wrapper.ui_state.current === screen,
		set_title: (t) => { page.set_title(t); document.title = t; },
	});
	if (wrapper.ui_state.current === screen) wrapper.ui_state.instance = instance;
}
