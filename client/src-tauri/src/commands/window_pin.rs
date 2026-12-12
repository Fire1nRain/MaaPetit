//! 主窗口「置顶（Pin）」与置顶态透明度管理模块
//!
//! 与 `fishing_overlay` 的区别：这里操作的是用户日常使用的 `main` 主窗口，不做位置锚定、
//! 不接管尺寸，只负责三件事：
//!
//! 1. `always_on_top` —— 让主窗口浮在「窗口化 / 无边框全屏」的游戏之上。
//!    独占全屏（exclusive fullscreen）由 DWM 直接接管输出，任何普通顶层窗口都无法覆盖，
//!    这是 Windows 的硬限制，不是本模块能绕过的。
//! 2. `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` —— 把主窗口排除在 `ScreenDC` /
//!    `DXGI_DesktopDup` 这类「抓桌面」的采集之外。游戏识别走的是按窗口采集，本身不受遮挡影响，
//!    但 MaaFramework 的截图方法可回退到桌面级采集，此时置顶窗口会直接污染识别帧。
//! 3. `WS_EX_LAYERED + LWA_ALPHA` —— 整窗不透明度。Tauri 没有跨平台窗口透明度 API，
//!    这是 Windows 上唯一无需重建窗口的运行时方案。仅在透明度 < 100% 时才挂 `WS_EX_LAYERED`，
//!    默认（100%）完全不动窗口样式，避免给 WebView2 引入不必要的合成路径风险。
//!
//! 置顶期间默认整窗点击穿透：点击直接落到下面的游戏里（摆作物、摆鲜花、点好感度都不会被
//! 窗口吃掉），按住 `Alt` 临时恢复交互，松开立即回到穿透。穿透是唯一会被持久化的开关，
//! 置顶与透明度都只是运行期状态。
//!
//! 两个 Win32 坑必须注意（都踩过）：
//! 1. 改动 `GWL_EXSTYLE` 会让分层窗口丢掉 `SetLayeredWindowAttributes` 设过的整窗 alpha，
//!    所以每次切穿透之后都要重设一次透明度，否则一按 Alt 就变回完全不透明；
//! 2. 同步状态时也要读 `Alt` 当前状态，否则用户正按着 Alt 拖滑块，每次 sync 都会把窗口
//!    重新锁成穿透，而跟踪线程以为「已经穿透了」，表现为 Alt 突然失效。

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::Duration;

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager, WebviewWindow};

pub const MAIN_WINDOW_LABEL: &str = "main";
const TRACKER_POLL_MS: u64 = 55;
const MIN_OPACITY: f64 = 0.40;
const MAX_OPACITY: f64 = 1.0;

/// 穿透 + Alt 解锁依赖 `GetAsyncKeyState`，只有 Windows 能实现。
/// 其它平台如果也把窗口锁成穿透，用户将没有任何办法解除——所以直接关掉这个能力。
#[cfg(target_os = "windows")]
const CLICK_THROUGH_SUPPORTED: bool = true;
#[cfg(not(target_os = "windows"))]
const CLICK_THROUGH_SUPPORTED: bool = false;

#[derive(Debug, Clone, Copy, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct WindowPinOptions {
    /// 是否置顶
    pub enabled: bool,
    /// 置顶态整窗不透明度（0.40 - 1.0），1.0 表示完全不透明
    #[serde(default = "default_opacity")]
    pub opacity: f64,
    /// 置顶时是否整窗点击穿透（前端持久化的用户偏好；按住 Alt 临时恢复交互）
    #[serde(default = "default_click_through")]
    pub click_through: bool,
}

fn default_opacity() -> f64 {
    MAX_OPACITY
}

fn default_click_through() -> bool {
    true
}

impl Default for WindowPinOptions {
    fn default() -> Self {
        Self {
            enabled: false,
            opacity: MAX_OPACITY,
            click_through: true,
        }
    }
}

impl WindowPinOptions {
    fn normalized(self) -> Self {
        Self {
            enabled: self.enabled,
            opacity: if self.opacity.is_finite() {
                self.opacity.clamp(MIN_OPACITY, MAX_OPACITY)
            } else {
                MAX_OPACITY
            },
            click_through: self.click_through,
        }
    }
}

struct PinState {
    options: WindowPinOptions,
    tracker_stop: Option<Arc<AtomicBool>>,
}

impl Default for PinState {
    fn default() -> Self {
        Self {
            options: WindowPinOptions::default(),
            tracker_stop: None,
        }
    }
}

static PIN_STATE: OnceLock<Mutex<PinState>> = OnceLock::new();

fn state_lock() -> &'static Mutex<PinState> {
    PIN_STATE.get_or_init(|| Mutex::new(PinState::default()))
}

#[cfg(target_os = "windows")]
mod win32_pin {
    use std::ffi::c_void;
    use tauri::WebviewWindow;

    const WDA_NONE: u32 = 0x0000_0000;
    const WDA_EXCLUDEFROMCAPTURE: u32 = 0x0000_0011;
    const GWL_EXSTYLE: i32 = -20;
    const WS_EX_LAYERED: isize = 0x0008_0000;
    const LWA_ALPHA: u32 = 0x0000_0002;
    const VK_MENU: i32 = 0x12;

    #[cfg(target_pointer_width = "64")]
    #[link(name = "user32")]
    extern "system" {
        fn SetWindowLongPtrW(hwnd: *mut c_void, n_index: i32, dw_new_long: isize) -> isize;
    }

    #[cfg(target_pointer_width = "32")]
    #[link(name = "user32")]
    extern "system" {
        #[link_name = "SetWindowLongW"]
        fn SetWindowLongPtrW(hwnd: *mut c_void, n_index: i32, dw_new_long: isize) -> isize;
    }

    #[link(name = "user32")]
    extern "system" {
        fn GetWindowLongPtrW(hwnd: *mut c_void, n_index: i32) -> isize;
        fn SetLayeredWindowAttributes(hwnd: *mut c_void, cr_key: u32, b_alpha: u8, dw_flags: u32)
            -> i32;
        fn SetWindowDisplayAffinity(hwnd: *mut c_void, dw_affinity: u32) -> i32;
        fn GetAsyncKeyState(v_key: i32) -> i16;
    }

    fn hwnd_of(window: &WebviewWindow) -> Option<*mut c_void> {
        let raw = window.hwnd().ok()?;
        let hwnd = raw.0 as *mut c_void;
        if hwnd.is_null() {
            None
        } else {
            Some(hwnd)
        }
    }

    /// 置顶期间把主窗口排除在桌面级截图之外，取消置顶时恢复可截取状态。
    pub fn set_capture_excluded(window: &WebviewWindow, excluded: bool) {
        let Some(hwnd) = hwnd_of(window) else {
            return;
        };
        let affinity = if excluded {
            WDA_EXCLUDEFROMCAPTURE
        } else {
            WDA_NONE
        };
        let ok = unsafe { SetWindowDisplayAffinity(hwnd, affinity) };
        if ok == 0 && excluded {
            // Win10 2004 之前没有 WDA_EXCLUDEFROMCAPTURE，退化为不影响截图的普通置顶。
            log::warn!("window_pin: SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE) failed");
        }
    }

    /// 整窗不透明度。`alpha >= 0.999` 时摘掉 `WS_EX_LAYERED`，让窗口回到默认合成路径。
    pub fn set_window_alpha(window: &WebviewWindow, alpha: f64) {
        let Some(hwnd) = hwnd_of(window) else {
            return;
        };
        let clamped = alpha.clamp(0.0, 1.0);
        unsafe {
            let style = GetWindowLongPtrW(hwnd, GWL_EXSTYLE);
            if clamped >= 0.999 {
                if style & WS_EX_LAYERED != 0 {
                    SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style & !WS_EX_LAYERED);
                }
                return;
            }
            if style & WS_EX_LAYERED == 0 {
                SetWindowLongPtrW(hwnd, GWL_EXSTYLE, style | WS_EX_LAYERED);
            }
            let byte = (clamped * 255.0).round().clamp(0.0, 255.0) as u8;
            SetLayeredWindowAttributes(hwnd, 0, byte, LWA_ALPHA);
        }
    }

    pub fn is_alt_pressed() -> bool {
        unsafe { (GetAsyncKeyState(VK_MENU) as u16 & 0x8000) != 0 }
    }
}

#[cfg(not(target_os = "windows"))]
mod win32_pin {
    use tauri::WebviewWindow;

    pub fn set_capture_excluded(_window: &WebviewWindow, _excluded: bool) {}

    /// 非 Windows 平台没有等价的整窗 alpha 接口，保持完全不透明。
    pub fn set_window_alpha(_window: &WebviewWindow, _alpha: f64) {}

    pub fn is_alt_pressed() -> bool {
        false
    }
}

fn apply_window_state(window: &WebviewWindow, options: WindowPinOptions) {
    if let Err(error) = window.set_always_on_top(options.enabled) {
        log::warn!("window_pin: set_always_on_top({}) failed: {}", options.enabled, error);
    }

    win32_pin::set_capture_excluded(window, options.enabled);

    let alpha = if options.enabled { options.opacity } else { MAX_OPACITY };
    // 同步时也要看 Alt：否则用户正按着 Alt 拖透明度滑块，每次 sync 都会把窗口重新锁成穿透，
    // 而跟踪线程的 `last_ignore` 仍是 false，会以为「已经穿透了」而不再处理，导致 Alt 失效。
    let ignore = options.enabled
        && options.click_through
        && CLICK_THROUGH_SUPPORTED
        && !win32_pin::is_alt_pressed();

    // 顺序不能反：改动 GWL_EXSTYLE 会让分层窗口丢掉 SetLayeredWindowAttributes 设过的 alpha，
    // 所以必须先切穿透、再重设 alpha，否则一按 Alt 透明度就跳回完全不透明。
    let _ = window.set_ignore_cursor_events(ignore);
    win32_pin::set_window_alpha(window, alpha);
}

fn stop_tracker_locked(st: &mut PinState) {
    if let Some(flag) = st.tracker_stop.take() {
        flag.store(true, Ordering::Release);
    }
}

fn ensure_tracker_running(app: &AppHandle) {
    let stop_flag = {
        let mut st = state_lock().lock().unwrap();
        if !st.options.enabled || !st.options.click_through || !CLICK_THROUGH_SUPPORTED {
            stop_tracker_locked(&mut st);
            return;
        }
        if let Some(existing) = &st.tracker_stop {
            if !existing.load(Ordering::Acquire) {
                return;
            }
        }
        let flag = Arc::new(AtomicBool::new(false));
        st.tracker_stop = Some(flag.clone());
        flag
    };

    let app_handle = app.clone();
    std::thread::Builder::new()
        .name("maapetit-window-pin".into())
        .spawn(move || {
            let mut last_ignore: Option<bool> = None;
            while !stop_flag.load(Ordering::Acquire) {
                let Some(window) = app_handle.get_webview_window(MAIN_WINDOW_LABEL) else {
                    break;
                };

                let (enabled, click_through, opacity) = {
                    let st = state_lock().lock().unwrap();
                    (st.options.enabled, st.options.click_through, st.options.opacity)
                };
                if !enabled || !click_through {
                    break;
                }

                // 按住 Alt 时临时恢复交互，让用户能把窗口拖开、调透明度或取消置顶；
                // 松手后立刻回到穿透状态，保证点击始终落在下面的游戏上。
                let want_interactive = win32_pin::is_alt_pressed();
                let ignore = !want_interactive;
                if last_ignore != Some(ignore) {
                    if window.set_ignore_cursor_events(ignore).is_ok() {
                        last_ignore = Some(ignore);
                        // 切换穿透会改写 GWL_EXSTYLE，分层窗口的 alpha 会被清掉，必须重设。
                        win32_pin::set_window_alpha(&window, opacity);
                    }
                }

                std::thread::sleep(Duration::from_millis(TRACKER_POLL_MS));
            }

            // 线程退出时兜底解除穿透，避免窗口被永久锁死。
            if let Some(window) = app_handle.get_webview_window(MAIN_WINDOW_LABEL) {
                let _ = window.set_ignore_cursor_events(false);
            }
        })
        .ok();
}

/// 主窗口同步置顶状态、透明度与穿透策略。
#[tauri::command]
pub fn sync_window_pin(app: AppHandle, options: WindowPinOptions) -> Result<(), String> {
    let options = options.normalized();
    {
        let mut st = state_lock().lock().unwrap();
        st.options = options;
        if !options.enabled {
            stop_tracker_locked(&mut st);
        }
    }

    let Some(window) = app.get_webview_window(MAIN_WINDOW_LABEL) else {
        return Ok(());
    };

    apply_window_state(&window, options);
    ensure_tracker_running(&app);
    Ok(())
}

/// 主窗口销毁/应用退出时复位窗口样式，避免残留置顶或半透明状态。
pub fn reset(app: &AppHandle) {
    {
        let mut st = state_lock().lock().unwrap();
        stop_tracker_locked(&mut st);
        st.options = WindowPinOptions::default();
    }
    if let Some(window) = app.get_webview_window(MAIN_WINDOW_LABEL) {
        apply_window_state(&window, WindowPinOptions::default());
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn clamps_opacity_into_supported_range() {
        let low = WindowPinOptions {
            enabled: true,
            opacity: 0.05,
            click_through: true,
        }
        .normalized();
        assert!((low.opacity - MIN_OPACITY).abs() < f64::EPSILON);

        let high = WindowPinOptions {
            enabled: true,
            opacity: 4.0,
            click_through: true,
        }
        .normalized();
        assert!((high.opacity - MAX_OPACITY).abs() < f64::EPSILON);
        assert!(high.enabled);
    }

    #[test]
    fn non_finite_opacity_falls_back_to_opaque() {
        let nan = WindowPinOptions {
            enabled: true,
            opacity: f64::NAN,
            click_through: true,
        }
        .normalized();
        assert!((nan.opacity - MAX_OPACITY).abs() < f64::EPSILON);
    }

    #[test]
    fn default_state_is_unpinned_and_opaque() {
        // 置顶与透明度都不持久化，任何一次冷启动都必须回到这个状态。
        let default = WindowPinOptions::default();
        assert!(!default.enabled);
        assert!((default.opacity - MAX_OPACITY).abs() < f64::EPSILON);
        // 穿透是持久化的用户偏好，默认开启（置顶后才真正生效）。
        assert!(default.click_through);
    }
}
