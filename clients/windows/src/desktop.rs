//! Per-task UI entry point. A parent pipe is also a lifetime lease.
use super::*;
use freefall_client_core::protocol::Mode;
use std::sync::{
    Arc,
    atomic::{AtomicBool, Ordering},
    mpsc,
};
use windows::Win32::{
    Foundation::{CloseHandle, HANDLE},
    Security::{GetTokenInformation, TOKEN_ELEVATION, TOKEN_QUERY, TokenElevation},
    System::Threading::{OpenProcess, OpenProcessToken, PROCESS_QUERY_LIMITED_INFORMATION},
    UI::WindowsAndMessaging::{IDYES, MB_DEFBUTTON2, MB_ICONWARNING, MB_SETFOREGROUND, MB_YESNO, MessageBoxW},
};
use windows::core::{HSTRING, w};

pub fn check_process(pid: u32) -> Result<(), String> {
    // SAFETY: query-only handles are closed exactly once; output is a TOKEN_ELEVATION.
    unsafe {
        let process =
            OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, false, pid).map_err(|_| "Cannot verify the process")?;
        let mut token = HANDLE::default();
        let opened = OpenProcessToken(process, TOKEN_QUERY, &mut token);
        let _ = CloseHandle(process);
        opened.map_err(|_| "Cannot verify the security token")?;
        let mut elevation = TOKEN_ELEVATION::default();
        let mut size = 0;
        let read = GetTokenInformation(
            token,
            TokenElevation,
            Some((&raw mut elevation).cast()),
            size_of::<TOKEN_ELEVATION>() as u32,
            &mut size,
        );
        let _ = CloseHandle(token);
        if read.is_err() || elevation.TokenIsElevated != 0 {
            return Err("Run Freefall and the target without administrator privileges".into());
        }
    }
    Ok(())
}

fn ask(text: &str) -> bool {
    // SAFETY: the strings live for the entire modal call. Failure defaults to No.
    unsafe {
        MessageBoxW(
            None,
            &HSTRING::from(text),
            w!("Freefall • Permission required"),
            MB_YESNO | MB_DEFBUTTON2 | MB_ICONWARNING | MB_SETFOREGROUND,
        ) == IDYES
    }
}

fn consent(name: &str) -> mpsc::Receiver<bool> {
    dialog(format!(
        "Allow Drive for {name} for this task?\n\nAfter Yes, bring {name} to the front within 15 seconds. Focus the intended field and release modifier keys.\n\nFreefall can move the pointer, click and type. Close sensitive content first. Press Esc twice to stop. Hooks cannot see input in administrator windows."
    ))
}

fn prompt(summary: &str) -> mpsc::Receiver<bool> {
    dialog(format!("Allow this action once?\n\n{summary}"))
}

fn dialog(text: String) -> mpsc::Receiver<bool> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let _ = tx.send(ask(&text));
    });
    rx
}

pub fn watch_parent() -> Arc<AtomicBool> {
    let flag = Arc::new(AtomicBool::new(false));
    let writer = flag.clone();
    std::thread::spawn(move || {
        let _ = std::io::stdin().read_line(&mut String::new());
        writer.store(true, Ordering::Release);
    });
    flag
}

pub fn stop_events() -> Vec<freefall_client_core::safety::UserEvent> {
    crate::hooks::hooks_lost(0.0).to_vec()
}

pub fn start(args: &[String]) -> Result<(), String> {
    let [port, mode, app] = args else {
        return Err("Invalid desktop request".into());
    };
    let port = port.parse::<u16>().map_err(|_| "Invalid port")?;
    let mode = Mode::parse(mode).ok_or("Unknown mode")?;
    let token = std::env::var("FREEFALL_SESSION").map_err(|_| "Missing session")?;
    let text = std::env::var("FREEFALL_REQUEST").map_err(|_| "Missing request")?;
    if token.is_empty() || text.trim().is_empty() || app.chars().any(|c| !c.is_alphanumeric() && !".-_ ".contains(c)) {
        return Err("Invalid desktop configuration".into());
    }
    let a = Args {
        brain: format!("ws://127.0.0.1:{port}/v1/session"),
        mode,
        text: Some(text),
        fake: false,
        private: (!app.trim().is_empty()).then(|| app.clone()),
        seconds: 180,
    };
    let ui = runner::Desktop {
        token,
        consent,
        foreground: win::input::foreground,
        prompt,
        point: |x, y| println!("POINT {x} {y}"),
    };
    interactive(&a, Some(ui), |line| {
        if line.starts_with("stopped:") {
            println!("STOPPED");
        }
    })
}
