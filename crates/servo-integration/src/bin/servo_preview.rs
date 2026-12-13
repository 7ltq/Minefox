#![cfg_attr(
    all(target_os = "windows", not(debug_assertions)),
    windows_subsystem = "windows"
)]

use std::cell::{Cell, RefCell};
use std::error::Error;
use std::rc::Rc;
use std::sync::Arc;
use std::time::{Duration, Instant};

use browser_core::network_policy::NetworkPolicy;
use browser_core::preferences::{Appearance, BrowserPreferences, SearchProvider};
use browser_core::profile::{Profile, ProfileStore};
use browser_core::{
    browser_features::{wheel_lines, SessionLinks},
    native_tabs::{NativeTabs, MAX_TABS},
    session::SessionDirectory,
    BrowserState,
};
use egui_glow::{CallbackFn, EguiGlow};
#[path = "../page_controls.rs"]
mod page_controls;
#[path = "../ui_icons.rs"]
mod ui_icons;
use euclid::{Point2D, Rect, Scale, Size2D};
use page_controls::{ControlOutcome, PageControl};
use servo::{
    Code, DevicePoint, EventLoopWaker, InputEvent, Key, KeyState, KeyboardEvent, Location,
    Modifiers, MouseButton, MouseButtonAction, MouseButtonEvent, MouseLeftViewportEvent,
    MouseMoveEvent, NamedKey, NavigationRequest, OffscreenRenderingContext, Opts,
    PermissionRequest, Preferences, RenderingContext, Servo, ServoBuilder, WebView, WebViewBuilder,
    WebViewDelegate, WheelDelta, WheelEvent, WheelMode, WindowRenderingContext,
};
use url::Url;
use winit::application::ApplicationHandler;
use winit::dpi::{LogicalSize, PhysicalSize};
use winit::event::{ElementState, MouseButton as WinitButton, MouseScrollDelta, WindowEvent};
use winit::event_loop::{ActiveEventLoop, ControlFlow, EventLoop, EventLoopProxy};
use winit::keyboard::{Key as WinitKey, NamedKey as WinitNamedKey};
use winit::raw_window_handle::{HasDisplayHandle, HasWindowHandle};
use winit::window::{Fullscreen, Icon, Theme, Window, WindowId};

#[derive(Debug)]
struct Wake;

#[derive(Clone)]
struct Waker(EventLoopProxy<Wake>);

impl EventLoopWaker for Waker {
    fn clone_box(&self) -> Box<dyn EventLoopWaker> {
        Box::new(self.clone())
    }

    fn wake(&self) {
        let _ = self.0.send_event(Wake);
    }
}

const FIXTURE_URL: &str = "https://lutra-smoke.invalid/";
const FIXTURE_TITLE: &str = "Lutra rendering fixture";

struct ResourceDelegate {
    policy: Rc<RefCell<NetworkPolicy>>,
    fixture: bool,
}

impl ResourceDelegate {
    fn handle(&self, load: servo::WebResourceLoad) {
        let url = load.request().url.clone();
        if self.fixture && url.host_str() == Some("lutra-smoke.invalid") {
            let mut response = servo::WebResourceResponse::new(url);
            response.headers.insert(
                "content-type",
                "text/html; charset=utf-8".parse().expect("static header"),
            );
            let mut intercepted = load.intercept(response);
            intercepted.send_body_data(include_bytes!("../smoke-fixture.html").to_vec());
            intercepted.finish();
        } else if self.policy.borrow_mut().should_block(&url) || self.fixture {
            load.intercept(servo::WebResourceResponse::new(url))
                .cancel();
        }
    }
}

impl servo::ServoDelegate for ResourceDelegate {
    fn load_web_resource(&self, load: servo::WebResourceLoad) {
        self.handle(load);
    }
}

struct Delegate {
    window: Rc<Window>,
    active: Cell<Option<servo::WebViewId>>,
    control: RefCell<Option<PageControl>>,
    fullscreen: Cell<Option<bool>>,
    resources: Rc<ResourceDelegate>,
    notices: RefCell<Vec<String>>,
    new_windows: RefCell<Vec<servo::CreateNewWebViewRequest>>,
    closed: RefCell<Vec<servo::WebViewId>>,
}

impl Delegate {
    fn active_matches(&self, view: &WebView) -> bool {
        self.active.get() == Some(view.id())
    }
}

impl WebViewDelegate for Delegate {
    fn notify_new_frame_ready(&self, _: WebView) {
        self.window.request_redraw();
    }

    fn notify_url_changed(&self, _: WebView, _: Url) {
        self.window.request_redraw();
    }

    fn notify_page_title_changed(&self, _: WebView, _: Option<String>) {
        self.window.request_redraw();
    }

    fn notify_history_changed(&self, _: WebView, _: Vec<Url>, _: usize) {
        self.window.request_redraw();
    }

    fn notify_load_status_changed(&self, _: WebView, _: servo::LoadStatus) {
        self.window.request_redraw();
    }

    fn notify_animating_changed(&self, _: WebView, _: bool) {
        self.window.request_redraw();
    }

    fn notify_cursor_changed(&self, view: WebView, _: servo::Cursor) {
        if self.active_matches(&view) {
            self.window.request_redraw();
        }
    }

    fn notify_crashed(&self, _: WebView, _: String, _: Option<String>) {
        self.notices
            .borrow_mut()
            .push("This page stopped responding. Reload it, or open a new tab.".into());
        self.window.request_redraw();
    }

    fn notify_closed(&self, view: WebView) {
        self.closed.borrow_mut().push(view.id());
        self.window.request_redraw();
    }

    fn request_create_new(&self, parent: WebView, request: servo::CreateNewWebViewRequest) {
        // The request does not expose a URL or user-gesture flag. Keep it bounded and
        // require an explicit browser action before creating the auxiliary view.
        if self.active_matches(&parent) && self.new_windows.borrow().is_empty() {
            self.new_windows.borrow_mut().push(request);
            self.window.request_redraw();
        }
    }

    fn notify_status_text_changed(&self, view: WebView, _: Option<String>) {
        if self.active_matches(&view) {
            self.window.request_redraw();
        }
    }

    fn notify_fullscreen_state_changed(&self, view: WebView, fullscreen: bool) {
        if self.active_matches(&view) {
            self.fullscreen.set(Some(fullscreen));
            self.window.request_redraw();
        }
    }

    fn show_embedder_control(&self, view: WebView, control: servo::EmbedderControl) {
        if !self.active_matches(&view) || matches!(&control, servo::EmbedderControl::InputMethod(_))
        {
            return;
        }
        let mut pending = self.control.borrow_mut();
        if pending.is_none() {
            *pending = Some(PageControl::new(view, control));
            self.window.request_redraw();
        }
    }

    fn hide_embedder_control(&self, view: WebView, id: servo::EmbedderControlId) {
        let mut pending = self.control.borrow_mut();
        if pending
            .as_ref()
            .is_some_and(|control| control.matches(view.id(), id))
        {
            *pending = None;
            self.window.request_redraw();
        }
    }

    fn load_web_resource(&self, _: WebView, load: servo::WebResourceLoad) {
        self.resources.handle(load);
    }

    fn request_permission(&self, view: WebView, request: PermissionRequest) {
        request.deny();
        if self.active_matches(&view) {
            self.notices.borrow_mut().push("This website requested a device permission. Lutra blocks device access in private sessions.".into());
            self.window.request_redraw();
        }
    }

    fn request_navigation(&self, view: WebView, request: NavigationRequest) {
        if servo_integration::ServoAdapter::accepts(&request.url)
            || request.url.as_str() == "about:blank"
        {
            request.allow();
        } else {
            request.deny();
            if self.active_matches(&view) {
                self.notices.borrow_mut().push("Navigation blocked. Lutra supports HTTPS websites without credentials in the address.".into());
                self.window.request_redraw();
            }
        }
    }
}

enum Action {
    NewTab,
    Select(usize),
    Close(usize),
    Navigate(Url),
    Back,
    Forward,
    Reload,
    Home,
    Reopen,
    Bookmark,
    RemoveBookmark(Url),
    ClearHistory,
    Zoom(f32),
    ResetZoom,
    Duplicate(usize),
    MoveTab(usize, usize),
    Pin(usize),
    Fullscreen,
    AddShortcut,
    RemoveShortcut(usize),
    OpenLink(Url),
    AddDomain,
    RemoveDomain(usize),
    AcceptWindow,
    DismissWindow,
    FocusAddress,
}

struct Engine {
    tabs: NativeTabs<WebView>,
    servo: Servo,
    gui: EguiGlow,
    context: Rc<OffscreenRenderingContext>,
    parent: Rc<WindowRenderingContext>,
    window: Rc<Window>,
    delegate: Rc<Delegate>,
    cursor: Option<DevicePoint>,
    modifiers: Modifiers,
    address: String,
    address_dirty: bool,
    focus_address: bool,
    page_focus: bool,
    window_focus: bool,
    status: String,
    viewport: egui::Rect,
    viewport_scale: f32,
    next_animation: Instant,
    first_frame: bool,
    home_search: String,
    links: SessionLinks,
    scroll_speed: f32,
    show_history: bool,
    show_bookmarks: bool,
    show_settings: bool,
    settings: BrowserPreferences,
    shortcut_name: String,
    shortcut_url: String,
    filter: String,
    last_title: String,
    last_dark: Option<bool>,
    domain_input: String,
    rendered_fixture: bool,
    profile_store: Option<ProfileStore>,
    profile_snapshot: Profile,
    save_at: Option<Instant>,
    logo: egui::TextureHandle,
}

fn session_options(session: &SessionDirectory) -> Opts {
    Opts {
        config_dir: Some(session.path().to_path_buf()),
        temporary_storage: true,
        ignore_certificate_errors: false,
        ..Opts::default()
    }
}

fn restricted_preferences() -> Preferences {
    Preferences {
        devtools_server_enabled: false,
        dom_webrtc_enabled: false,
        dom_webrtc_transceiver_enabled: false,
        dom_geolocation_enabled: false,
        dom_bluetooth_enabled: false,
        dom_bluetooth_testing_enabled: false,
        dom_gamepad_enabled: false,
        dom_webxr_enabled: false,
        dom_credential_management_enabled: false,
        dom_async_clipboard_enabled: false,
        ..Preferences::default()
    }
}

fn window_icon() -> Option<Icon> {
    let image = image::load_from_memory(include_bytes!("../../../../assets/lutra.png"))
        .ok()?
        .into_rgba8();
    let (width, height) = image.dimensions();
    Icon::from_rgba(image.into_raw(), width, height).ok()
}

impl Engine {
    fn start(
        event_loop: &ActiveEventLoop,
        waker: Waker,
        initial: Option<Url>,
        session: &SessionDirectory,
        smoke_render: bool,
        temporary: bool,
    ) -> Result<Self, Box<dyn Error>> {
        eprintln!("[Lutra] Initializing Servo");
        let servo = ServoBuilder::default()
            .opts(session_options(session))
            .preferences(restricted_preferences())
            .event_loop_waker(Box::new(waker))
            .build();
        servo.setup_logging();
        let resources = Rc::new(ResourceDelegate {
            policy: Rc::new(RefCell::new(NetworkPolicy::default())),
            fixture: smoke_render,
        });
        servo.set_delegate(resources.clone());
        eprintln!("[Lutra] Servo initialized; creating window");
        let display = event_loop.display_handle()?;
        let window = Rc::new(
            event_loop.create_window(
                Window::default_attributes()
                    .with_title("Lutra")
                    .with_visible(false)
                    .with_window_icon(window_icon())
                    .with_inner_size(LogicalSize::new(1180.0, 760.0))
                    .with_min_inner_size(LogicalSize::new(640.0, 420.0)),
            )?,
        );
        let handle = window.window_handle()?;
        eprintln!("[Lutra] Creating graphics context");
        let parent = Rc::new(
            WindowRenderingContext::new(display, handle, window.inner_size())
                .map_err(|error| format!("Rendering context: {error:?}"))?,
        );
        parent
            .make_current()
            .map_err(|error| format!("Graphics context: {error:?}"))?;
        eprintln!("[Lutra] Creating offscreen framebuffer");
        let context = Rc::new(parent.offscreen_context(window.inner_size()));
        context
            .make_current()
            .map_err(|error| format!("Offscreen context: {error:?}"))?;
        eprintln!("[Lutra] Initializing interface painter");
        let gui = EguiGlow::new(event_loop, context.glow_gl_api(), None, None, false);
        let mut visuals = egui::Visuals::dark();
        visuals.panel_fill = egui::Color32::from_rgb(24, 25, 29);
        visuals.selection.bg_fill = egui::Color32::from_rgb(56, 87, 127);
        gui.egui_ctx.set_visuals(visuals);
        gui.egui_ctx.all_styles_mut(|style| {
            style
                .text_styles
                .insert(egui::TextStyle::Small, egui::FontId::proportional(12.0));
            style
                .text_styles
                .insert(egui::TextStyle::Body, egui::FontId::proportional(15.0));
            style
                .text_styles
                .insert(egui::TextStyle::Button, egui::FontId::proportional(14.0));
            style
                .text_styles
                .insert(egui::TextStyle::Heading, egui::FontId::proportional(22.0));
        });

        let logo_image =
            image::load_from_memory(include_bytes!("../../../../assets/lutra.png"))?.into_rgba8();
        let logo = gui.egui_ctx.load_texture(
            "lutra-logo",
            egui::ColorImage::from_rgba_unmultiplied(
                [logo_image.width() as usize, logo_image.height() as usize],
                logo_image.as_raw(),
            ),
            egui::TextureOptions::LINEAR,
        );
        let (profile_store, profile, profile_error) = if temporary {
            (None, Profile::default(), String::new())
        } else {
            match ProfileStore::for_user().and_then(|store| store.load().map(|profile| (store, profile))) {
                Ok((store, profile)) => (Some(store), profile, String::new()),
                Err(error) => (None, Profile::default(), format!("Your settings could not be read: {error}. This session will not overwrite them.")),
            }
        };
        let mut links = SessionLinks::default();
        links.restore_bookmarks(&profile.bookmarks);
        {
            let mut policy = resources.policy.borrow_mut();
            policy.block_known_domains = profile.block_known_domains;
            for domain in &profile.blocked_domains {
                let _ = policy.add_domain(domain);
            }
        }
        let delegate = Rc::new(Delegate {
            window: window.clone(),
            active: Cell::new(None),
            control: RefCell::new(None),
            fullscreen: Cell::new(None),
            resources,
            notices: RefCell::new(Vec::new()),
            new_windows: RefCell::new(Vec::new()),
            closed: RefCell::new(Vec::new()),
        });
        let mut engine = Self {
            tabs: NativeTabs::default(),
            servo,
            gui,
            context,
            parent,
            window,
            delegate,
            cursor: None,
            modifiers: Modifiers::empty(),
            address: String::new(),
            address_dirty: false,
            focus_address: true,
            page_focus: false,
            window_focus: true,
            status: profile_error,
            viewport: egui::Rect::NOTHING,
            viewport_scale: 1.0,
            next_animation: Instant::now(),
            first_frame: false,
            home_search: String::new(),
            links,
            scroll_speed: profile.scroll_speed,
            show_history: false,
            show_bookmarks: false,
            show_settings: false,
            settings: profile.preferences.clone(),
            shortcut_name: String::new(),
            shortcut_url: String::new(),
            filter: String::new(),
            last_title: String::new(),
            last_dark: None,
            domain_input: String::new(),
            rendered_fixture: false,
            profile_store,
            profile_snapshot: profile,
            save_at: None,
            logo,
        };
        if let Some(url) = initial {
            engine.apply(Action::Navigate(url));
        }
        engine.window.set_visible(true);
        eprintln!("[Lutra] Window initialized");
        engine.window.request_redraw();
        Ok(engine)
    }

    fn input(&self, event: InputEvent) {
        if let Some(view) = self.tabs.active() {
            view.notify_input_event(event);
        }
    }

    fn queue_profile_save(&mut self) {
        if self.profile_store.is_none() {
            return;
        }
        let policy = self.delegate.resources.policy.borrow();
        let profile = Profile {
            version: 1,
            preferences: self.settings.clone(),
            bookmarks: self.links.bookmarks().to_vec(),
            scroll_speed: self.scroll_speed,
            block_known_domains: policy.block_known_domains,
            blocked_domains: policy.custom_domains().to_vec(),
        };
        if profile != self.profile_snapshot {
            self.profile_snapshot = profile;
            self.save_at = Some(Instant::now() + Duration::from_millis(500));
        }
    }

    fn save_profile(&mut self) {
        if self.save_at.take().is_none() {
            return;
        }
        if let Some(store) = &self.profile_store {
            if let Err(error) = store.save(&self.profile_snapshot) {
                self.status = format!("Could not save your settings: {error}");
                self.window.request_redraw();
            }
        }
    }

    fn focus_page(&mut self, focused: bool) {
        self.page_focus = focused;
        if let Some(view) = self.tabs.active() {
            view.set_focused(focused && self.window_focus);
        }
    }

    fn switch<F: FnOnce(&mut NativeTabs<WebView>) -> bool>(&mut self, change: F) {
        self.delegate.control.borrow_mut().take();
        self.delegate.new_windows.borrow_mut().clear();
        self.delegate.active.set(None);
        self.delegate.fullscreen.set(None);
        if let Some(view) = self.tabs.active() {
            view.set_focused(false);
            view.hide();
        }
        let changed = change(&mut self.tabs);
        if let Some(view) = self.tabs.active() {
            view.show();
            view.set_focused(false);
        }
        self.delegate
            .active
            .set(self.tabs.active().map(WebView::id));
        self.page_focus = false;
        self.cursor = None;
        self.address = self
            .tabs
            .active()
            .and_then(WebView::url)
            .map(|url| url.to_string())
            .unwrap_or_default();
        self.address_dirty = false;
        self.focus_address = self.tabs.active().is_none();
        self.home_search.clear();
        if changed {
            self.status.clear();
        }
    }

    fn apply(&mut self, action: Action) {
        match action {
            Action::FocusAddress => {
                self.window.set_fullscreen(None);
                if let Some(view) = self.tabs.active() {
                    view.exit_fullscreen();
                }
                self.focus_page(false);
                self.focus_address = true;
            }
            Action::DismissWindow => {
                self.delegate.new_windows.borrow_mut().clear();
            }
            Action::AcceptWindow => {
                let request = self.delegate.new_windows.borrow_mut().pop();
                if self.tabs.slots().len() >= self.settings.max_tabs {
                    self.status =
                        "Tab limit reached. Close a tab before opening another window.".into();
                } else if let Some(request) = request {
                    self.switch(|tabs| tabs.open());
                    let view = request
                        .builder(self.context.clone())
                        .hidpi_scale_factor(Scale::new(self.window.scale_factor() as f32))
                        .delegate(self.delegate.clone())
                        .build();
                    view.show();
                    view.set_focused(self.window_focus);
                    let _ = self.tabs.insert_active(view);
                    self.focus_page(true);
                }
            }
            Action::AddDomain => {
                match self
                    .delegate
                    .resources
                    .policy
                    .borrow_mut()
                    .add_domain(&self.domain_input)
                {
                    Ok(()) => {
                        self.domain_input.clear();
                        self.status.clear();
                    }
                    Err(error) => self.status = error.to_owned(),
                }
            }
            Action::RemoveDomain(index) => {
                self.delegate
                    .resources
                    .policy
                    .borrow_mut()
                    .remove_domain(index);
            }
            Action::OpenLink(url) => {
                if self.tabs.slots().len() < self.settings.max_tabs
                    && servo_integration::ServoAdapter::accepts(&url)
                {
                    self.apply(Action::NewTab);
                    self.apply(Action::Navigate(url));
                } else {
                    self.status = "Cannot open link: unsupported address or tab limit.".into();
                }
            }
            Action::Duplicate(index) => {
                if self.tabs.slots().len() < self.settings.max_tabs {
                    let url = self
                        .tabs
                        .slots()
                        .get(index)
                        .and_then(Option::as_ref)
                        .and_then(WebView::url);
                    self.apply(Action::NewTab);
                    if let Some(url) = url {
                        self.apply(Action::Navigate(url));
                    }
                }
            }
            Action::MoveTab(from, to) => {
                self.tabs.move_tab(from, to);
            }
            Action::Pin(index) => {
                self.tabs.toggle_pin(index);
            }
            Action::Fullscreen => {
                if self.window.fullscreen().is_some() {
                    self.window.set_fullscreen(None);
                    if let Some(view) = self.tabs.active() {
                        view.exit_fullscreen();
                    }
                } else {
                    self.window.set_fullscreen(Some(Fullscreen::Borderless(
                        self.window.current_monitor(),
                    )));
                }
                self.cursor = None;
            }
            Action::AddShortcut => {
                match self
                    .settings
                    .add_shortcut(&self.shortcut_name, &self.shortcut_url)
                {
                    Ok(()) => {
                        self.shortcut_name.clear();
                        self.shortcut_url.clear();
                        self.status.clear();
                    }
                    Err(error) => self.status = error.to_owned(),
                }
            }
            Action::RemoveShortcut(index) => {
                if index < self.settings.shortcuts.len() {
                    self.settings.shortcuts.remove(index);
                }
            }
            Action::Home => {
                self.switch(|tabs| {
                    tabs.clear_active();
                    true
                });
            }
            Action::Reopen => {
                if self.tabs.slots().len() < self.settings.max_tabs {
                    if let Some(url) = self.links.reopen() {
                        self.apply(Action::NewTab);
                        self.apply(Action::Navigate(url));
                    }
                }
            }
            Action::Bookmark => {
                if let Some(url) = self.tabs.active().and_then(WebView::url) {
                    self.links.toggle_bookmark(url);
                }
            }
            Action::RemoveBookmark(url) => {
                self.links.remove_bookmark(&url);
            }
            Action::ClearHistory => {
                self.links.clear_history();
                for view in self.tabs.slots().iter().flatten() {
                    view.clear_session_history();
                }
            }
            Action::Zoom(factor) => {
                if let Some(view) = self.tabs.active() {
                    view.set_page_zoom((view.page_zoom() * factor).clamp(0.5, 3.0));
                }
            }
            Action::ResetZoom => {
                if let Some(view) = self.tabs.active() {
                    view.set_page_zoom(1.0);
                }
            }
            Action::NewTab => {
                if self.tabs.slots().len() >= self.settings.max_tabs {
                    self.status = "Tab limit reached.".into();
                } else {
                    self.switch(|tabs| tabs.open());
                }
            }
            Action::Select(index) => {
                if index != self.tabs.active_index() {
                    self.switch(|tabs| tabs.select(index));
                }
            }
            Action::Close(index) => {
                if self.tabs.is_pinned(index) {
                    self.status = "Unpin this tab before closing it.".into();
                    return;
                }
                if let Some(url) = self
                    .tabs
                    .slots()
                    .get(index)
                    .and_then(Option::as_ref)
                    .and_then(WebView::url)
                {
                    self.links.record_closed(url);
                }
                if index == self.tabs.active_index() {
                    self.switch(|tabs| tabs.close(index));
                } else {
                    self.tabs.close(index);
                }
            }
            Action::Navigate(url) => {
                if !servo_integration::ServoAdapter::accepts(&url) {
                    self.status = "Only HTTPS websites are supported.".into();
                    return;
                }
                self.delegate.control.borrow_mut().take();
                self.address = url.to_string();
                self.address_dirty = false;
                self.status.clear();
                self.gui.egui_ctx.memory_mut(|memory| {
                    if let Some(id) = memory.focused() {
                        memory.surrender_focus(id);
                    }
                });
                self.focus_page(true);
                if let Some(view) = self.tabs.active() {
                    view.load(url);
                } else {
                    let view = WebViewBuilder::new(&self.servo, self.context.clone())
                        .url(url)
                        .hidpi_scale_factor(Scale::new(self.window.scale_factor() as f32))
                        .delegate(self.delegate.clone())
                        .build();
                    view.show();
                    view.set_focused(self.window_focus);
                    let _ = self.tabs.insert_active(view);
                }
            }
            Action::Back => {
                self.address_dirty = false;
                if let Some(view) = self.tabs.active() {
                    if view.can_go_back() {
                        view.go_back(1);
                    }
                }
            }
            Action::Forward => {
                self.address_dirty = false;
                if let Some(view) = self.tabs.active() {
                    if view.can_go_forward() {
                        view.go_forward(1);
                    }
                }
            }
            Action::Reload => {
                if let Some(view) = self.tabs.active() {
                    view.reload();
                }
            }
        }
        self.delegate
            .active
            .set(self.tabs.active().map(WebView::id));
        self.window.request_redraw();
    }

    fn draw(&mut self) {
        let closed = std::mem::take(&mut *self.delegate.closed.borrow_mut());
        for id in closed {
            if let Some(index) = self
                .tabs
                .slots()
                .iter()
                .position(|slot| slot.as_ref().is_some_and(|view| view.id() == id))
            {
                self.apply(Action::Close(index));
            }
        }
        let notice = {
            let mut notices = self.delegate.notices.borrow_mut();
            let last = notices.pop();
            notices.clear();
            last
        };
        if let Some(notice) = notice {
            self.status = notice;
        }
        if let Some(fullscreen) = self.delegate.fullscreen.take() {
            self.window.set_fullscreen(if fullscreen {
                Some(Fullscreen::Borderless(self.window.current_monitor()))
            } else {
                None
            });
        }
        let size = self.window.inner_size();
        if size.width == 0 || size.height == 0 || self.context.make_current().is_err() {
            return;
        }

        if let Some(url) = self.tabs.active().and_then(WebView::url) {
            self.links.record_visit(url);
        }
        let dark = match self.settings.appearance {
            Appearance::Light => false,
            Appearance::Dark => true,
            Appearance::System => self.window.theme() != Some(Theme::Light),
        };
        if self.last_dark != Some(dark) {
            let mut visuals = if dark {
                egui::Visuals::dark()
            } else {
                egui::Visuals::light()
            };
            visuals.panel_fill = if dark {
                egui::Color32::from_rgb(24, 25, 29)
            } else {
                egui::Color32::from_rgb(248, 249, 251)
            };
            self.gui.egui_ctx.set_visuals(visuals);
            self.last_dark = Some(dark);
        }
        let mut action = None;
        let Self {
            tabs,
            gui,
            context,
            parent,
            window,
            address,
            address_dirty,
            focus_address,
            status,
            viewport,
            viewport_scale,
            links,
            home_search,
            scroll_speed,
            show_history,
            show_bookmarks,
            show_settings,
            settings,
            shortcut_name,
            shortcut_url,
            filter,
            last_title,
            delegate,
            domain_input,
            logo,
            profile_store,
            ..
        } = self;
        let view = tabs.active();
        let fixture_ready = delegate.resources.fixture
            && view.is_some_and(|view| {
                matches!(view.load_status(), servo::LoadStatus::Complete)
                    && view.page_title().as_deref() == Some(FIXTURE_TITLE)
            });

        if !*address_dirty {
            if let Some(url) = view.and_then(WebView::url) {
                if address.as_str() != url.as_str() {
                    *address = url.to_string();
                }
            }
        }

        let caption = view
            .and_then(WebView::page_title)
            .filter(|title| !title.is_empty())
            .unwrap_or_else(|| "New tab".into());
        let caption = format!("{} — Lutra", caption.chars().take(160).collect::<String>());
        if *last_title != caption {
            window.set_title(&caption);
            *last_title = caption;
        }
        let mut control_outcome = ControlOutcome::Pending;
        let mut pending = delegate.control.borrow_mut().take();
        gui.run(window, |ui| {
            let style = ui.style_mut();
            style.spacing.button_padding = egui::vec2(10.0, 6.0);
            style.spacing.interact_size.y = 30.0;
            style.visuals.selection.bg_fill = if dark { egui::Color32::from_rgb(52, 72, 98) } else { egui::Color32::from_rgb(208, 225, 246) };
            if window.fullscreen().is_none() {
            egui::Panel::bottom("session_status").frame(egui::Frame::new().fill(ui.visuals().panel_fill).inner_margin(egui::Margin::symmetric(12, 4))).show_inside(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new("Private session").small().color(ui.visuals().weak_text_color()));
                    ui.separator();
                    let text = view.and_then(WebView::status_text).unwrap_or_else(|| format!("{} tab{} · Servo", tabs.slots().len(), if tabs.slots().len() == 1 { "" } else { "s" }));
                    ui.add(egui::Label::new(egui::RichText::new(text).small()).truncate());
                });
            });
            egui::Panel::top("tabs")
                .frame(egui::Frame::new().fill(ui.visuals().panel_fill).inner_margin(6))
                .show_inside(ui, |ui| {
                    ui.horizontal(|ui| {
                        ui.image((logo.id(), egui::vec2(26.0, 26.0)));
                        if ui.add_enabled(tabs.slots().len() < settings.max_tabs, egui::Button::new("+")).on_hover_text("New tab · Ctrl+T").clicked() {
                            action = Some(Action::NewTab);
                        }
                        egui::ScrollArea::horizontal().id_salt("tab_strip").show(ui, |ui| {
                            ui.horizontal(|ui| {
                                for (index, slot) in tabs.slots().iter().enumerate() {
                                    let url = slot.as_ref().and_then(WebView::url);
                                    let title = slot.as_ref().and_then(WebView::page_title).filter(|title| !title.is_empty()).unwrap_or_else(|| url.as_ref().and_then(Url::host_str).unwrap_or("New tab").to_owned());
                                    let mut text: String = title.chars().take(28).collect();
                                    if tabs.is_pinned(index) { text = format!("● {text}"); }
                                    if slot.as_ref().is_some_and(|view| !matches!(view.load_status(), servo::LoadStatus::Complete)) {
                                        text = format!("… {text}");
                                    }
                                    let response = ui.selectable_label(index == tabs.active_index(), text).on_hover_text(url.as_ref().map(Url::as_str).unwrap_or(&title));
                                    if response.clicked() { action = Some(Action::Select(index)); }
                                    if response.middle_clicked() && !tabs.is_pinned(index) { action = Some(Action::Close(index)); }
                                    response.context_menu(|ui| {
                                        if ui.button(if tabs.is_pinned(index) { "Unpin tab" } else { "Pin tab" }).clicked() { action = Some(Action::Pin(index)); ui.close(); }
                                        if ui.add_enabled(tabs.slots().len() < settings.max_tabs, egui::Button::new("Duplicate tab")).clicked() { action = Some(Action::Duplicate(index)); ui.close(); }
                                        if ui.add_enabled(index > 0, egui::Button::new("Move left")).clicked() { action = Some(Action::MoveTab(index, index - 1)); ui.close(); }
                                        if ui.add_enabled(index + 1 < tabs.slots().len(), egui::Button::new("Move right")).clicked() { action = Some(Action::MoveTab(index, index + 1)); ui.close(); }
                                        if ui.add_enabled(!tabs.is_pinned(index), egui::Button::new("Close tab")).clicked() { action = Some(Action::Close(index)); ui.close(); }
                                    });
                                    if !tabs.is_pinned(index) && ui.small_button("×").clicked() { action = Some(Action::Close(index)); }
                                }
                            });
                        });
                    });
                });

            egui::Panel::top("browser_controls")
                .frame(egui::Frame::new().fill(ui.visuals().panel_fill).inner_margin(8))
                .show_inside(ui, |ui| {
                    ui.horizontal(|ui| {
                        if ui_icons::button(ui, ui_icons::Icon::Home, true, "New-tab page · Alt+Home").clicked() { action = Some(Action::Home); }
                        if ui_icons::button(ui, ui_icons::Icon::Back, view.is_some_and(WebView::can_go_back), "Back · Alt+Left").clicked() {
                            action = Some(Action::Back);
                        }
                        if ui_icons::button(ui, ui_icons::Icon::Forward, view.is_some_and(WebView::can_go_forward), "Forward · Alt+Right").clicked() {
                            action = Some(Action::Forward);
                        }
                        if ui_icons::button(ui, ui_icons::Icon::Reload, view.is_some(), "Reload · Ctrl+R / F5").clicked() {
                            action = Some(Action::Reload);
                        }
                        let width = (ui.available_width() - 144.0).max(60.0);
                        let field = ui.add_sized([width, 32.0], egui::TextEdit::singleline(&mut *address).id_salt("address").hint_text("Search or enter an HTTPS address").margin(egui::vec2(10.0, 7.0)));
                        if field.changed() {
                            *address_dirty = true;
                        }
                        if *focus_address {
                            field.request_focus();
                            if let Some(mut state) = egui::TextEdit::load_state(ui.ctx(), field.id) {
                                state.cursor.set_char_range(Some(egui::text::CCursorRange::two(egui::text::CCursor::new(0), egui::text::CCursor::new(address.chars().count()))));
                                state.store(ui.ctx(), field.id);
                            }
                            *focus_address = false;
                        }
                        let enter = field.lost_focus() && ui.input(|input| input.key_pressed(egui::Key::Enter));
                        let go = ui.button("Go").clicked();
                        let bookmarked = view.and_then(WebView::url).is_some_and(|url| links.bookmarks().contains(&url));
                        if ui.add_enabled(view.is_some(), egui::Button::new(if bookmarked { "★" } else { "☆" })).on_hover_text("Save bookmark · Ctrl+D").clicked() { action = Some(Action::Bookmark); }
                        ui.menu_button("☰", |ui| {
                            if ui.button("Bookmarks        Ctrl+B").clicked() { *show_bookmarks = true; *show_settings = false; *show_history = false; ui.close(); }
                            if ui.button("Session history  Ctrl+H").clicked() { *show_history = true; *show_settings = false; *show_bookmarks = false; ui.close(); }
                            if ui.button("Settings").clicked() { *show_settings = true; *show_bookmarks = false; *show_history = false; ui.close(); }
                            ui.separator();
                            if ui.button("Reopen closed tab   Ctrl+Shift+T").clicked() { action = Some(Action::Reopen); ui.close(); }
                            if ui.button("Fullscreen          F11").clicked() { action = Some(Action::Fullscreen); ui.close(); }
                            ui.separator();
                            ui.label(egui::RichText::new("Lutra 0.11 · Rust + Servo").small());
                        });
                        if enter || go {
                            match BrowserState::parse_address_with(address, settings.search) {
                                Ok(url) => action = Some(Action::Navigate(url)),
                                Err(error) => *status = error.to_owned(),
                            }
                        }
                    });
                    let origin = view.and_then(WebView::url).filter(servo_integration::ServoAdapter::accepts)
                        .map(|url| url.origin().ascii_serialization());
                    ui.horizontal(|ui| {
                        ui.label(egui::RichText::new(origin.as_deref().unwrap_or("Private new tab")).small());
                        if view.is_some_and(|view| !matches!(view.load_status(), servo::LoadStatus::Complete)) { ui.spinner(); ui.label("Loading"); }
                        if let Some(view) = view {
                            if ui.small_button("−").clicked() { action = Some(Action::Zoom(1.0 / 1.1)); }
                            if ui.small_button(format!("{:.0}%", view.page_zoom() * 100.0)).on_hover_text("Reset zoom").clicked() { action = Some(Action::ResetZoom); }
                            if ui.small_button("+").clicked() { action = Some(Action::Zoom(1.1)); }
                        }
                        if ui.small_button("Bookmarks").clicked() { *show_bookmarks = !*show_bookmarks; *show_settings = false; *show_history = false; }
                        if ui.small_button("History").clicked() { *show_history = !*show_history; *show_settings = false; *show_bookmarks = false; }
                    });
                    if !status.is_empty() {
                        ui.horizontal_wrapped(|ui| {
                            if ui.small_button("×").on_hover_text("Dismiss message").clicked() { status.clear(); }
                            ui.label(egui::RichText::new(status.as_str()).color(if dark { egui::Color32::from_rgb(244, 194, 110) } else { egui::Color32::from_rgb(130, 77, 12) }));
                        });
                    }
                    if !delegate.new_windows.borrow().is_empty() {
                        ui.horizontal_wrapped(|ui| {
                            ui.label("This page wants to open another tab.");
                            if ui.button("Open tab").clicked() { action = Some(Action::AcceptWindow); }
                            if ui.button("Dismiss").clicked() { action = Some(Action::DismissWindow); }
                        });
                    }
                });

            if *show_settings || *show_history || *show_bookmarks {
                egui::Panel::right("browser_sidebar").default_size(300.0).size_range(260.0..=360.0).resizable(true).show_inside(ui, |ui| {
                    egui::ScrollArea::vertical().id_salt("sidebar_scroll").show(ui, |ui| {
                    if *show_settings {
                        ui.heading("Settings");
                        ui.label("Appearance");
                        ui.horizontal(|ui| {
                            ui.selectable_value(&mut settings.appearance, Appearance::System, "System");
                            ui.selectable_value(&mut settings.appearance, Appearance::Light, "Light");
                            ui.selectable_value(&mut settings.appearance, Appearance::Dark, "Dark");
                        });
                        ui.label("Search engine");
                        for provider in SearchProvider::ALL { ui.radio_value(&mut settings.search, provider, provider.label()); }
                        ui.add(egui::Slider::new(&mut settings.max_tabs, tabs.slots().len().max(1)..=MAX_TABS).text("Tab limit"));
                        ui.separator();
                        ui.label("Home shortcuts");
                        ui.add(egui::TextEdit::singleline(shortcut_name).hint_text("Shortcut name"));
                        ui.add(egui::TextEdit::singleline(shortcut_url).hint_text("https://example.com"));
                        if ui.button("Add shortcut").clicked() { action = Some(Action::AddShortcut); }
                        for (index, shortcut) in settings.shortcuts.iter().enumerate() {
                            ui.horizontal(|ui| {
                                ui.label(&shortcut.label);
                                if ui.small_button("×").clicked() { action = Some(Action::RemoveShortcut(index)); }
                            });
                        }
                        ui.separator();
                        ui.add(egui::Slider::new(scroll_speed, 0.5..=3.0).text("Scroll speed"));
                        if ui.button("Reset scroll speed").clicked() { *scroll_speed = 1.0; }
                        ui.separator();
                        ui.heading("Privacy");
                        {
                            let mut policy = delegate.resources.policy.borrow_mut();
                            ui.label("HTTPS browsing. Device access is blocked.");
                            ui.checkbox(&mut policy.block_known_domains, "Block starter tracker domains");
                            ui.label(format!("Blocked requests: {}", policy.blocked_count()));
                            ui.add(egui::TextEdit::singleline(domain_input).hint_text("tracker.example.com"));
                            if ui.button("Block domain").clicked() { action = Some(Action::AddDomain); }
                            for (index, domain) in policy.custom_domains().iter().enumerate() {
                                ui.horizontal(|ui| {
                                    ui.label(domain);
                                    if ui.small_button("×").clicked() { action = Some(Action::RemoveDomain(index)); }
                                });
                            }
                            ui.label("A small starter list. Other tracking may still be possible.");
                        }
                        ui.separator();
                        if let Some(store) = profile_store {
                            ui.label("Settings, shortcuts and bookmarks are saved locally. Cookies and browsing history are temporary.");
                            ui.label(egui::RichText::new(store.path().display().to_string()).small()).on_hover_text("Local settings file");
                        } else {
                            ui.label("Temporary mode: nothing is saved to your Lutra profile.");
                        }
                        if ui.button("Close settings").clicked() { *show_settings = false; }
                    }
                    if *show_bookmarks {
                        ui.heading("Bookmarks");
                        egui::ScrollArea::vertical().id_salt("bookmarks").max_height(220.0).show(ui, |ui| {
                            for url in links.bookmarks().iter().rev() {
                                ui.horizontal(|ui| {
                                    if ui.add(egui::Button::new(url.as_str()).wrap()).clicked() { action = Some(Action::Navigate(url.clone())); }
                                    if ui.small_button("×").clicked() { action = Some(Action::RemoveBookmark(url.clone())); }
                                });
                            }
                        });
                        if links.bookmarks().is_empty() { ui.label("Save a page with the star or Ctrl+D. Your bookmarks will appear here."); }
                        if ui.button("Close bookmarks").clicked() { *show_bookmarks = false; }
                    }
                    if *show_history {
                        ui.heading("Session history");
                        ui.add(egui::TextEdit::singleline(filter).hint_text("Search history"));
                        if ui.button("Clear list").clicked() { action = Some(Action::ClearHistory); }
                        if ui.button("Reopen closed tab").clicked() { action = Some(Action::Reopen); }
                        egui::ScrollArea::vertical().id_salt("history").max_height(240.0).show(ui, |ui| {
                            for url in links.history().iter().rev().filter(|url| url.as_str().to_lowercase().contains(&filter.to_lowercase())) {
                                if ui.add(egui::Button::new(url.as_str()).wrap()).clicked() { action = Some(Action::Navigate(url.clone())); }
                            }
                        });
                        if links.history().is_empty() { ui.label("Pages you visit in this session appear here. This list is not saved when you quit."); }
                        if ui.button("Close history").clicked() { *show_history = false; }
                    }
                    });
                });
            }
            }
            let rect = ui.available_rect_before_wrap();
            let scale = ui.ctx().pixels_per_point();
            *viewport = rect;
            *viewport_scale = scale;

            if let Some(view) = view {
                let width = (rect.width() * scale).round().max(1.0) as u32;
                let height = (rect.height() * scale).round().max(1.0) as u32;
                let current = view.size();
                if current.width != width as f32 || current.height != height as f32 {
                    view.resize(PhysicalSize::new(width, height));
                }
                view.paint();
                if pending.is_none() && ui.ctx().input(|input| input.pointer.hover_pos().is_some_and(|position| rect.contains(position))) {
                    ui.ctx().set_cursor_icon(match view.cursor() {
                        servo::Cursor::None => egui::CursorIcon::None,
                        servo::Cursor::Pointer => egui::CursorIcon::PointingHand,
                        servo::Cursor::Text | servo::Cursor::VerticalText => egui::CursorIcon::Text,
                        servo::Cursor::Crosshair => egui::CursorIcon::Crosshair,
                        servo::Cursor::Wait => egui::CursorIcon::Wait,
                        servo::Cursor::Progress => egui::CursorIcon::Progress,
                        servo::Cursor::NotAllowed | servo::Cursor::NoDrop => egui::CursorIcon::NotAllowed,
                        servo::Cursor::Grab => egui::CursorIcon::Grab,
                        servo::Cursor::Grabbing => egui::CursorIcon::Grabbing,
                        servo::Cursor::Move | servo::Cursor::AllScroll => egui::CursorIcon::Move,
                        _ => egui::CursorIcon::Default,
                    });
                }
                if let Some(composite) = context.render_to_parent_callback() {
                    ui.layer_painter(egui::LayerId::background()).add(egui::PaintCallback {
                        rect,
                        callback: Arc::new(CallbackFn::new(move |info, painter| {
                            let pixels = info.viewport_in_pixels();
                            let destination = Rect::new(
                                Point2D::new(pixels.left_px, pixels.from_bottom_px),
                                Size2D::new(pixels.width_px, pixels.height_px),
                            );
                            composite(painter.gl(), destination);
                        })),
                    });
                }
            } else {
                // Clear the last Servo frame when returning to a local tab. The
                // root egui UI is transparent and does not clear the framebuffer.
                ui.painter().rect_filled(rect, 0.0, ui.visuals().panel_fill);
                egui::ScrollArea::vertical().id_salt("home_scroll").show(ui, |ui| { ui.vertical_centered(|ui| {
                    ui.add_space((rect.height() * 0.12).max(8.0));
                    ui.image((logo.id(), egui::vec2(80.0, 80.0)));
                    ui.add_space(8.0);
                    ui.label(egui::RichText::new("Lutra").size(42.0).strong());
                    ui.label(egui::RichText::new("A quieter way to browse.").size(16.0).color(ui.visuals().weak_text_color()));
                    ui.add_space(24.0);
                    let search = ui.add_sized([(rect.width() - 32.0).clamp(120.0, 520.0), 42.0], egui::TextEdit::singleline(home_search).id_salt("home_search").hint_text(format!("Search with {} or enter a website", settings.search.label())).margin(egui::vec2(14.0, 12.0)));
                    if (search.lost_focus() && ui.input(|input| input.key_pressed(egui::Key::Enter))) || ui.button("Search").clicked() {
                        match BrowserState::parse_address_with(home_search, settings.search) {
                            Ok(url) => { action = Some(Action::Navigate(url)); home_search.clear(); }
                            Err(error) => *status = error.to_owned(),
                        }
                    }
                    ui.add_space(14.0);
                    ui.label(egui::RichText::new("YOUR SHORTCUTS").small().color(ui.visuals().weak_text_color()));
                    let button_font = egui::TextStyle::Button.resolve(ui.style());
                    let shortcuts_width: f32 = settings.shortcuts.iter().map(|shortcut| {
                        ui.painter().layout_no_wrap(shortcut.label.clone(), button_font.clone(), ui.visuals().text_color()).size().x + 20.0
                    }).sum::<f32>() + ui.spacing().item_spacing.x * settings.shortcuts.len().saturating_sub(1) as f32;
                    let shortcut_offset = ((ui.available_width() - shortcuts_width) * 0.5).max(0.0);
                    ui.horizontal_wrapped(|ui| {
                        ui.add_space(shortcut_offset);
                        for shortcut in &settings.shortcuts {
                            if ui.button(&shortcut.label).on_hover_text(shortcut.url.as_str()).clicked() { action = Some(Action::Navigate(shortcut.url.clone())); }
                        }
                    });
                    ui.add_space(24.0);
                    ui.label(egui::RichText::new("Private browsing · no saved history").small().color(ui.visuals().weak_text_color()));
                    ui.label(egui::RichText::new("Ctrl+L  Address   ·   Ctrl+T  New tab   ·   Ctrl+B  Bookmarks").small().color(ui.visuals().weak_text_color()));
                    ui.add_space(8.0);
                    ui.label(egui::RichText::new("Experimental Servo engine. Some websites may not work yet.").small().color(ui.visuals().weak_text_color()));
                }); });
            }
            if let Some(control) = pending.as_mut() {
                control_outcome = control.draw(ui.ctx());
            }
        });
        match control_outcome {
            ControlOutcome::Pending => {
                if let Some(control) = pending.take() {
                    *delegate.control.borrow_mut() = Some(control);
                }
            }
            ControlOutcome::Done => {
                pending.take();
            }
            ControlOutcome::OpenLink(url) => {
                pending.take();
                action = Some(Action::OpenLink(url));
            }
        }

        if context.make_current().is_ok() {
            parent.prepare_for_rendering();
            gui.paint(window);
            parent.present();
            if fixture_ready {
                self.rendered_fixture = true;
            }
            if !self.first_frame {
                self.first_frame = true;
                eprintln!("[Lutra] First interface frame submitted");
            }
        }
        if gui.egui_ctx.has_requested_repaint() {
            window.request_redraw();
        }
        if let Some(action) = action {
            self.apply(action);
        }
        self.queue_profile_save();
    }

    fn handle(&mut self, event: WindowEvent) {
        let control_open = self.delegate.control.borrow().is_some();
        let page_pointer = !control_open && self.tabs.active().is_some() && self.cursor.is_some();
        let response = self.gui.on_window_event(&self.window, &event);
        if response.repaint && !matches!(&event, WindowEvent::RedrawRequested) {
            self.window.request_redraw();
        }
        match event {
            WindowEvent::RedrawRequested => self.draw(),
            WindowEvent::Resized(size) if size.width != 0 && size.height != 0 => {
                if self.parent.size() != size {
                    self.parent.resize(size);
                }
                self.cursor = None;
                self.window.request_redraw();
            }
            WindowEvent::ScaleFactorChanged { scale_factor, .. } => {
                for view in self.tabs.slots().iter().flatten() {
                    view.set_hidpi_scale_factor(Scale::new(scale_factor as f32));
                }
                self.cursor = None;
                self.window.request_redraw();
            }
            WindowEvent::CursorMoved { position, .. } => {
                if control_open {
                    self.cursor = None;
                    return;
                }
                let logical = egui::pos2(
                    position.x as f32 / self.viewport_scale,
                    position.y as f32 / self.viewport_scale,
                );
                if self.viewport.contains(logical) {
                    let relative = logical - self.viewport.min;
                    let point = DevicePoint::new(
                        relative.x * self.viewport_scale,
                        relative.y * self.viewport_scale,
                    );
                    self.cursor = Some(point);
                    self.input(InputEvent::MouseMove(MouseMoveEvent::new(point.into())));
                } else if self.cursor.take().is_some() {
                    self.input(InputEvent::MouseLeftViewport(
                        MouseLeftViewportEvent::default(),
                    ));
                }
            }
            WindowEvent::CursorLeft { .. } => {
                self.cursor = None;
                self.input(InputEvent::MouseLeftViewport(
                    MouseLeftViewportEvent::default(),
                ));
            }
            WindowEvent::MouseInput { state, button, .. } => {
                if state == ElementState::Pressed && !control_open {
                    self.focus_page(page_pointer);
                }
                if page_pointer {
                    if let Some(point) = self.cursor {
                        let button = match button {
                            WinitButton::Left => MouseButton::Primary,
                            WinitButton::Middle => MouseButton::Auxiliary,
                            WinitButton::Right => MouseButton::Secondary,
                            WinitButton::Back => MouseButton::Back,
                            WinitButton::Forward => MouseButton::Forward,
                            WinitButton::Other(value) => MouseButton::Other(value),
                        };
                        let action = match state {
                            ElementState::Pressed => MouseButtonAction::Down,
                            ElementState::Released => MouseButtonAction::Up,
                        };
                        self.input(InputEvent::MouseButton(MouseButtonEvent::new(
                            action,
                            button,
                            point.into(),
                        )));
                    }
                }
            }
            WindowEvent::MouseWheel { delta, .. } if page_pointer => {
                if let Some(point) = self.cursor {
                    let (x, y, mode) = match delta {
                        MouseScrollDelta::LineDelta(x, y) => {
                            let (x, y) = wheel_lines(x, y, self.scroll_speed);
                            (x, y, WheelMode::DeltaLine)
                        }
                        MouseScrollDelta::PixelDelta(p) => (p.x, p.y, WheelMode::DeltaPixel),
                    };
                    if self.modifiers.contains(Modifiers::CONTROL) && y != 0.0 {
                        self.apply(Action::Zoom(if y > 0.0 { 1.1 } else { 1.0 / 1.1 }));
                    } else {
                        self.input(InputEvent::Wheel(WheelEvent::new(
                            WheelDelta { x, y, z: 0.0, mode },
                            point.into(),
                        )));
                        self.window.request_redraw();
                    }
                }
            }
            WindowEvent::ModifiersChanged(value) => {
                let state = value.state();
                self.modifiers = Modifiers::empty();
                self.modifiers.set(Modifiers::SHIFT, state.shift_key());
                self.modifiers.set(Modifiers::CONTROL, state.control_key());
                self.modifiers.set(Modifiers::ALT, state.alt_key());
                self.modifiers.set(Modifiers::META, state.super_key());
            }
            WindowEvent::ThemeChanged(_) => {
                self.window.request_redraw();
            }
            WindowEvent::Focused(focused) => {
                self.window_focus = focused;
                if !focused {
                    self.modifiers = Modifiers::empty();
                    self.focus_page(false);
                }
            }
            WindowEvent::KeyboardInput { event, .. } => {
                if control_open {
                    self.window.request_redraw();
                    return;
                }
                if event.state == ElementState::Pressed && !event.repeat {
                    let shortcut = match &event.logical_key {
                        WinitKey::Named(WinitNamedKey::F6) => Some(Action::FocusAddress),
                        WinitKey::Named(WinitNamedKey::F5) => Some(Action::Reload),
                        WinitKey::Named(WinitNamedKey::F11) => Some(Action::Fullscreen),
                        WinitKey::Named(WinitNamedKey::Escape)
                            if self.window.fullscreen().is_some() =>
                        {
                            Some(Action::Fullscreen)
                        }
                        WinitKey::Named(WinitNamedKey::ArrowLeft)
                            if self.modifiers.contains(Modifiers::ALT) =>
                        {
                            Some(Action::Back)
                        }
                        WinitKey::Named(WinitNamedKey::ArrowRight)
                            if self.modifiers.contains(Modifiers::ALT) =>
                        {
                            Some(Action::Forward)
                        }
                        WinitKey::Named(WinitNamedKey::Home)
                            if self.modifiers.contains(Modifiers::ALT) =>
                        {
                            Some(Action::Home)
                        }
                        WinitKey::Named(WinitNamedKey::Tab)
                            if self.modifiers.contains(Modifiers::CONTROL) =>
                        {
                            let len = self.tabs.slots().len();
                            let offset = if self.modifiers.contains(Modifiers::SHIFT) {
                                len - 1
                            } else {
                                1
                            };
                            Some(Action::Select((self.tabs.active_index() + offset) % len))
                        }
                        _ => None,
                    };
                    if let Some(action) = shortcut {
                        self.apply(action);
                        return;
                    }
                }
                if self.modifiers.contains(Modifiers::CONTROL) {
                    if let WinitKey::Character(key) = &event.logical_key {
                        let shortcut = match key.to_ascii_lowercase().as_str() {
                            "t" if self.modifiers.contains(Modifiers::SHIFT) => {
                                Some(Action::Reopen)
                            }
                            "t" => Some(Action::NewTab),
                            "r" => Some(Action::Reload),
                            "d" => Some(Action::Bookmark),
                            "h" => {
                                if event.state == ElementState::Pressed && !event.repeat {
                                    self.show_history = !self.show_history;
                                    self.show_settings = false;
                                    self.show_bookmarks = false;
                                    self.focus_page(false);
                                    self.window.request_redraw();
                                }
                                return;
                            }
                            "b" => {
                                if event.state == ElementState::Pressed && !event.repeat {
                                    self.show_bookmarks = !self.show_bookmarks;
                                    self.show_settings = false;
                                    self.show_history = false;
                                    self.focus_page(false);
                                    self.window.request_redraw();
                                }
                                return;
                            }
                            "1" | "2" | "3" | "4" | "5" | "6" | "7" | "8" | "9" => {
                                let number = key.parse::<usize>().unwrap_or(1);
                                Some(Action::Select(if number == 9 {
                                    self.tabs.slots().len() - 1
                                } else {
                                    number - 1
                                }))
                            }
                            "+" | "=" => Some(Action::Zoom(1.1)),
                            "-" => Some(Action::Zoom(1.0 / 1.1)),
                            "0" => Some(Action::ResetZoom),
                            "w" => Some(Action::Close(self.tabs.active_index())),
                            "l" => Some(Action::FocusAddress),
                            _ => None,
                        };
                        if let Some(action) = shortcut {
                            if event.state == ElementState::Pressed && !event.repeat {
                                self.apply(action);
                            }
                            return;
                        }
                    }
                }
                if self.page_focus && self.window_focus {
                    if let Some(key) = translate_key(&event.logical_key) {
                        let state = match event.state {
                            ElementState::Pressed => KeyState::Down,
                            ElementState::Released => KeyState::Up,
                        };
                        self.input(InputEvent::Keyboard(KeyboardEvent::new_without_event(
                            state,
                            key,
                            Code::Unidentified,
                            Location::Standard,
                            self.modifiers,
                            event.repeat,
                            false,
                        )));
                    }
                }
            }
            _ => {}
        }
    }
}

impl Drop for Engine {
    fn drop(&mut self) {
        self.queue_profile_save();
        self.save_profile();
        if self.context.make_current().is_ok() {
            self.tabs = NativeTabs::default();
            self.servo.spin_event_loop();
            self.gui.destroy();
        }
    }
}

fn translate_key(key: &WinitKey) -> Option<Key> {
    let named = match key {
        WinitKey::Character(text) => return Some(Key::Character(text.to_string())),
        WinitKey::Named(key) => match key {
            WinitNamedKey::Enter => NamedKey::Enter,
            WinitNamedKey::Tab => NamedKey::Tab,
            WinitNamedKey::Backspace => NamedKey::Backspace,
            WinitNamedKey::Delete => NamedKey::Delete,
            WinitNamedKey::Escape => NamedKey::Escape,
            WinitNamedKey::ArrowUp => NamedKey::ArrowUp,
            WinitNamedKey::ArrowDown => NamedKey::ArrowDown,
            WinitNamedKey::ArrowLeft => NamedKey::ArrowLeft,
            WinitNamedKey::ArrowRight => NamedKey::ArrowRight,
            WinitNamedKey::Home => NamedKey::Home,
            WinitNamedKey::End => NamedKey::End,
            WinitNamedKey::PageUp => NamedKey::PageUp,
            WinitNamedKey::PageDown => NamedKey::PageDown,
            WinitNamedKey::Space => return Some(Key::Character(" ".into())),
            _ => return None,
        },
        _ => return None,
    };
    Some(Key::Named(named))
}

struct App {
    session: SessionDirectory,
    initial: Option<(Waker, Option<Url>)>,
    engine: Option<Engine>,
    error: Option<String>,
    smoke: bool,
    smoke_render: bool,
    temporary: bool,
    smoke_exit_at: Option<Instant>,
}

impl ApplicationHandler<Wake> for App {
    fn resumed(&mut self, event_loop: &ActiveEventLoop) {
        if let Some((waker, url)) = self.initial.take() {
            match Engine::start(
                event_loop,
                waker,
                url,
                &self.session,
                self.smoke_render,
                self.temporary || self.smoke,
            ) {
                Ok(engine) => self.engine = Some(engine),
                Err(error) => {
                    self.error = Some(error.to_string());
                    event_loop.exit();
                }
            }
        }
    }

    fn user_event(&mut self, _: &ActiveEventLoop, _: Wake) {
        if let Some(engine) = &self.engine {
            engine.servo.spin_event_loop();
        }
    }

    fn about_to_wait(&mut self, event_loop: &ActiveEventLoop) {
        let Some(engine) = &mut self.engine else {
            return;
        };
        if engine
            .save_at
            .is_some_and(|deadline| Instant::now() >= deadline)
        {
            engine.save_profile();
        }
        if self.smoke {
            if engine.first_frame && (!self.smoke_render || engine.rendered_fixture) {
                let deadline = *self
                    .smoke_exit_at
                    .get_or_insert_with(|| Instant::now() + Duration::from_secs(2));
                if Instant::now() >= deadline {
                    if self.smoke_render {
                        eprintln!("[Lutra] Rendering fixture check passed");
                    } else {
                        eprintln!("[Lutra] Startup smoke check passed");
                    }
                    event_loop.exit();
                    return;
                }
                event_loop.set_control_flow(ControlFlow::WaitUntil(deadline));
            } else {
                event_loop.set_control_flow(ControlFlow::WaitUntil(
                    Instant::now() + Duration::from_millis(100),
                ));
                engine.window.request_redraw();
            }
            return;
        }
        if !engine.tabs.active().is_some_and(WebView::animating)
            || engine.window.is_minimized() == Some(true)
        {
            event_loop.set_control_flow(
                engine
                    .save_at
                    .map(ControlFlow::WaitUntil)
                    .unwrap_or(ControlFlow::Wait),
            );
            return;
        }
        let now = Instant::now();
        if now >= engine.next_animation {
            engine.servo.spin_event_loop();
            engine.next_animation = now + Duration::from_millis(16);
        }
        event_loop.set_control_flow(ControlFlow::WaitUntil(
            engine
                .save_at
                .map(|deadline| deadline.min(engine.next_animation))
                .unwrap_or(engine.next_animation),
        ));
    }

    fn window_event(&mut self, event_loop: &ActiveEventLoop, id: WindowId, event: WindowEvent) {
        let Some(engine) = &mut self.engine else {
            return;
        };
        if engine.window.id() != id {
            return;
        }
        if matches!(&event, WindowEvent::CloseRequested) {
            event_loop.exit();
            return;
        }
        engine.handle(event);
        engine.servo.spin_event_loop();
    }
}

fn check_config() -> Result<(), Box<dyn Error>> {
    let session = SessionDirectory::create()?;
    let path = session.path().to_path_buf();
    let opts = session_options(&session);
    let prefs = restricted_preferences();
    if !opts.temporary_storage
        || opts.ignore_certificate_errors
        || opts.config_dir.as_deref() != Some(path.as_path())
        || prefs.devtools_server_enabled
        || prefs.dom_webrtc_enabled
        || prefs.dom_webrtc_transceiver_enabled
        || prefs.dom_geolocation_enabled
        || prefs.dom_bluetooth_enabled
        || prefs.dom_bluetooth_testing_enabled
        || prefs.dom_gamepad_enabled
        || prefs.dom_webxr_enabled
        || prefs.dom_credential_management_enabled
        || prefs.dom_async_clipboard_enabled
    {
        return Err("Unexpected engine configuration".into());
    }
    session.close()?;
    if path.exists() {
        return Err("Session directory was not removed".into());
    }
    println!("Configuration and session cleanup checks passed.");
    Ok(())
}

#[cfg(target_os = "windows")]
fn check_graphics_files() -> Result<(), Box<dyn Error>> {
    let executable = std::env::current_exe()?;
    let directory = executable
        .parent()
        .ok_or("Executable directory unavailable")?;
    for name in ["libEGL.dll", "libGLESv2.dll"] {
        if !directory.join(name).is_file() {
            return Err(format!(
                "Required graphics library is missing: {name}. Extract the complete Lutra package."
            )
            .into());
        }
    }
    Ok(())
}

#[cfg(not(target_os = "windows"))]
fn check_graphics_files() -> Result<(), Box<dyn Error>> {
    Ok(())
}

fn run() -> Result<(), Box<dyn Error>> {
    rustls::crypto::aws_lc_rs::default_provider()
        .install_default()
        .map_err(|_| "Could not initialize TLS")?;
    let mut args = std::env::args().skip(1).collect::<Vec<_>>();
    let temporary = args.iter().any(|arg| arg == "--temporary");
    args.retain(|arg| arg != "--temporary");
    let argument = args.first().cloned();
    if matches!(argument.as_deref(), Some("--help" | "-h")) {
        println!("Lutra 0.11 — Rust + Servo\nUsage: Lutra.exe [--temporary] [URL or search terms]\n--temporary       Do not read or write saved settings and bookmarks\n--check-config    Check privacy configuration and session cleanup\n--smoke-startup   Verify the native window starts\n--smoke-render    Verify the offline rendering fixture");
        return Ok(());
    }
    if argument.as_deref().is_some_and(|arg| {
        arg.starts_with('-')
            && !matches!(
                arg,
                "--check-config" | "--smoke-startup" | "--smoke-render" | "--test-page"
            )
    }) {
        return Err("Unknown option. Use --help for available options.".into());
    }
    if argument.as_deref() == Some("--check-config") {
        return check_config();
    }
    check_graphics_files()?;
    let test_page = argument.as_deref() == Some("--test-page");
    let smoke_render = argument.as_deref() == Some("--smoke-render") || test_page;
    let smoke = !test_page && (smoke_render || argument.as_deref() == Some("--smoke-startup"));
    let initial = if smoke_render {
        Some(Url::parse(FIXTURE_URL)?)
    } else if smoke {
        None
    } else {
        argument
            .map(|_| BrowserState::parse_address(&args.join(" ")))
            .transpose()?
    };
    if initial
        .as_ref()
        .is_some_and(|url| !servo_integration::ServoAdapter::accepts(url))
    {
        return Err("Only HTTPS websites without credentials are supported".into());
    }
    let event_loop = EventLoop::<Wake>::with_user_event().build()?;
    event_loop.set_control_flow(ControlFlow::Wait);
    let mut app = App {
        session: SessionDirectory::create()?,
        initial: Some((Waker(event_loop.create_proxy()), initial)),
        engine: None,
        error: None,
        smoke,
        smoke_render,
        temporary,
        smoke_exit_at: None,
    };
    let run_result = event_loop.run_app(&mut app);
    let smoke_ok = !smoke
        || app
            .smoke_exit_at
            .is_some_and(|deadline| Instant::now() >= deadline);
    drop(app.engine.take());
    let cleanup_result = app.session.close();
    run_result?;
    if let Some(error) = app.error {
        return Err(error.into());
    }
    cleanup_result?;
    if !smoke_ok {
        return Err("Startup smoke check ended before first frame".into());
    }
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        eprintln!("Lutra could not start: {error}");
        #[cfg(target_os = "windows")]
        if !std::env::args().any(|arg| arg.starts_with("--smoke-") || arg == "--check-config") {
            // A packaged Windows application has no console. Keep startup failures visible.
            #[link(name = "user32")]
            extern "system" {
                fn MessageBoxW(
                    window: *mut std::ffi::c_void,
                    text: *const u16,
                    caption: *const u16,
                    flags: u32,
                ) -> i32;
            }
            let text = format!("Lutra could not start.\n\n{error}\n\nKeep Lutra.exe, libEGL.dll and libGLESv2.dll in the same folder. Run start-lutra-diagnostic.bat to save a detailed log.").encode_utf16().chain(Some(0)).collect::<Vec<_>>();
            let caption = "Lutra — startup problem"
                .encode_utf16()
                .chain(Some(0))
                .collect::<Vec<_>>();
            unsafe {
                MessageBoxW(std::ptr::null_mut(), text.as_ptr(), caption.as_ptr(), 0x10);
            }
        }
        std::process::exit(1);
    }
}
