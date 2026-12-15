# Freefall for Windows 11 x64

## Install the desktop preview

1. Open [Windows desktop builds](https://github.com/theindianfeast/freefall/actions/workflows/windows-desktop.yml) and choose a successful run on the intended commit. Sign in to GitHub to download the **Freefall-0.3.N-x64.msi** artifact.
2. Download the matching .sha256 file. Compare it with the installer job summary and the output of `Get-FileHash .\Freefall-*-x64.msi` in PowerShell.
3. The MSI is **unsigned**. A hash checks file integrity and does not establish publisher identity. Follow your Windows security policy. Double-click the MSI for a machine-wide installation. To add a desktop shortcut, run `msiexec /i "Freefall-0.3.N-x64.msi" DESKTOPSHORTCUT=1` with the actual filename.
4. Launch Freefall from Start as a normal user. Windows 11 includes the .NET Framework 4.8 desktop runtime. Python, the brain and the Rust client ship inside the installer. No development tools are required.

Quit Freefall in the tray before installing a newer MSI or using Settings → Apps → Installed apps → Freefall → Uninstall. Newer MSI versions use the same upgrade code. Turn off launch at sign-in before uninstalling. The per-user profile and encrypted keys in `%LOCALAPPDATA%\Freefall` survive removal. Delete the folder to forget the profile. Windows sign-in uses the current user's Run registry entry named Freefall.

## First task

Start in **Dry run** with the local demo. Type any request and press **Start task** to try a scripted response. Demo never needs a key, contacts a provider or posts input. For a real task, select OpenAI, Anthropic, Gemini or OpenRouter under Settings, enter a vision-capable model ID and API key, then save. Provider requests may incur charges. The app encrypts each key with Windows DPAPI for the current user. Other processes running as that same user are inside this trust boundary.

Enable push-to-talk under Settings and allow desktop microphone access in Windows privacy settings. Hold the button, speak, release, review the local Windows dictation transcript and press Start. Speech requires an installed recognizer matching your language. The history tab is session-only. Minimize to the tray, double-click to restore or use the tray menu to stop or quit.

| Mode | Behavior |
|---|---|
| Dry run | Plans and reports without injecting input |
| Guide | Gives advice and briefly marks point targets with a blue ring |
| Background | Uses UI Automation and posted messages on one running private app |
| Drive | Requires a named private app and a new native consent prompt per task. May move the pointer, type and click |

Leave the private app field empty only if you are comfortable sharing the primary display. For private capture enter an executable name such as `notepad`. The topmost matching instance is bound by process ID and creation time. Close other instances if uncertain. The selected cloud provider receives screenshots, task text and available target UI context. Password controls reported through UI Automation are protected, but screenshots can still contain sensitive information. Hide secrets before starting.

**Press Esc twice to stop**, or use Stop in the app or tray. Input in elevated windows may be invisible to the hooks. Drive and sensitive actions use separate prompts with No as the default. The desktop refuses elevated processes and targets whose elevation cannot be checked. Do not run the app as administrator.

## Architecture and limits

`desktop/` contains a WPF shell. It launches the bundled interpreter in isolated mode without a console. A private pipe supplies the task and selected credential. Each task gets an ephemeral loopback server, a random single-session token and one Rust process. The Rust process receives the token and task without the provider key. Closing the pipe signals cancellation. Input release uses the native client's normal stop and drop paths. A process crash or operating-system failure can still interrupt cleanup.

This preview supports a primary display and basic point guidance. It lacks the full macOS ink palette, always-on conversation, model discovery, global talk shortcut and persistent chat. Some modern apps reject posted input. Review speech recognition, mixed-DPI placement, interactions with real models, consent prompts, takeover, sign-in and upgrades on a physical Windows 11 machine before deployment.

## Command-line client

The Windows client: the shared Rust core (`../core`) plus real Windows
backends. One binary, `freefall-windows`, talks to the brain over the loopback
WebSocket like the macOS app does.

```
freefall-windows [--brain ws://127.0.0.1:8765/v1/session] [--text "..."]
                 [--mode dry-run|background|guide] [--private APP] [--seconds N]
freefall-windows --fake ...      # fake backends, any OS: nothing captured or touched
```

Dry-run is the default. Full screen is the default capture scope; `--private
APP` (the executable name, e.g. `notepad`) binds the session to the topmost
running instance of that app (pid plus process creation time). The client
prints what it shares before the first frame, and Windows draws its yellow
capture border around it while the run lasts. Esc twice stops everything.

Command results and replies go to stdout. The exit status is 0 when the task
is done, when you stopped it with Esc twice, or when there was no `--text`
(a connection check); 1 when the brain stopped the task, `--seconds` ran out
first or the run failed (no brain, for one), with the reason on stderr; 2 for bad arguments, including a blank
`--text`. The Linux client (`freefall-linux`) shares this runner.

If every build script fails on Windows with `LNK1104: cannot open file
...build_script_build-*.exe`, the checkout path is too long: files under
`clients\target` add about 130 characters, and the linker cannot open paths
over 260. Clone to a shorter path, or point Cargo at a short folder for the
session:

```powershell
$env:CARGO_TARGET_DIR = "C:\ft"
```

## What each part does

| Part | Windows API | Decisions (tested on any OS) |
|---|---|---|
| Process identity, window list | `OpenProcess` + `GetProcessTimes` (exited processes refused), `EnumWindows`, `IsWindowVisible`, `IsIconic`, `DWMWA_CLOAKED`, `DWMWA_EXTENDED_FRAME_BOUNDS` | `winlist.rs` |
| Capture, full screen | Windows.Graphics.Capture monitor item, D3D11 staging readback, WIC JPEG | `frame.rs` (crop, downscale to 1920 wide) |
| Capture, Private mode | one capture item per top-level window of the target, composited on black; no window or a failed window capture means no frame; `Frame.owner` is the target | `frame.rs` (composite), `winlist.rs` (paint order) |
| Accessibility | `IUIAutomation`, `ElementFromHandleBuildCache` on the target's windows, one cache request (control view, subtree) | `uia.rs` (`to_ax`, rect mapping, re-locating an element) |
| Secure fields | `IsPassword` cached; the value is never in the cache request and is read afterwards for plain fields only, never for a password field or under one; a password field is never acted on by element | `uia.rs` (`reads_value`, `plan_act`) |
| Act, background | `InvokePattern`, `TogglePattern`, `SelectionItemPattern`, `ExpandCollapsePattern`, `ValuePattern.SetValue`, `SetFocus`; raw lines as messages posted to the target's own windows (`WindowFromPoint` checked against the target; keys go to the target thread's focus window, or, when Windows reports none because the app is in the background, its caret window, active window, then topmost window). The pointer never moves. Shortcuts with modifiers need drive mode. | `uia.rs` (`plan_act`), `background.rs`, `winlist.rs` (`first_window`) |
| Act, drive | `SendInput`, every record tagged `EVENT_TAG` in `dwExtraInfo`; refused while the user holds left or right Shift, Ctrl, Alt or Win (keys the agent holds itself are left out); in Private mode every point and press must be on the target's window and keys go out only while it is in front; punctuation through `VkKeyScanExW` on the foreground layout | `keys.rs` (`drive`, `modifier_guard`, `require_on_target`) |
| Held keys and buttons | what the agent holds (`hold control`, `hold mouse`) is tracked and let go of on Esc twice, takeover, `release all`, a `SendInput` that Windows cuts short (including a character left half typed) and exit; `computer.input.nack` lists what was released | core `plan::Held`, `Input::release_all`; `keys.rs` |
| Esc twice, takeover | `WH_KEYBOARD_LL` and `WH_MOUSE_LL` on their own thread, never swallowing input; the session polls them between brain messages and before every command; if the hook loop fails (`GetMessageW` returns -1) the session stops as if Esc was pressed twice | `hooks.rs`, core `safety.rs`, `session.rs` (`poll_user`) |

Esc twice stops the session in every mode. Takeover (user input interrupting
the agent) applies while commands run or the agent holds a key or button,
and not in background or guide mode, as in the macOS app: the rest of the
batch never runs and held keys are let go.

Esc twice may not reach Freefall while a window running as administrator
has focus: Windows does not pass input meant for an elevated window to a
non-elevated process's hooks. Click a normal window first, or close the
terminal running `freefall-windows`. The client says so before the first frame.

The headless command line refuses Drive. Only the desktop path presents native consent and a separate prompt for each confirmation request.

The session sends `platform: "windows"` in `session.create`, so the brain plans
ctrl shortcuts (`cmd` is the Windows key there), the safety gate confirms
Shift+Delete and checks other combos for risk, and typed text goes through
the Windows shell deny rules.

Coordinates: the client is per-monitor DPI aware (v2), so global points are
physical pixels and every display reports scale 1. Display 1 is the primary
monitor.

## Tests

```
make test-windows      # every decision above, on any OS
make check-windows     # the real backends type-check for x86_64-pc-windows-msvc, warnings denied
make test-clients      # plus the real brain: tests/brain_platform.rs checks ctrl is planned for this client
```

`tests/e2e_windows.rs` runs on a real Windows desktop only (the
`windows-latest` CI job sets `FREEFALL_WINDOWS_E2E=1`): it starts the brain
with a scripted fake model and the fixture app (`src/bin/fixture.rs`: a Name
field, a Password field holding a known secret, a button), binds to the
fixture in Private mode, types into the field and presses the button through
UI Automation, and checks that the fixture saw the press, the secret never
appeared in any tree, every read and frame was the fixture's, a full-screen
frame is a JPEG of the primary display, and the hooks turn the user's Esc
twice into a stop while ignoring the agent's own tagged Esc.

## Automated Windows build

Run the Windows desktop workflow manually on GitHub or push to the fork's `windows11-desktop` branch. The workflow runs Python and Rust tests, exercises the native Windows fixture, verifies the standalone CPython archive against a pinned release digest, builds the MSI, installs it, checks shortcuts and starts the installed WPF application with `--smoke`. This exercises DPAPI and a simulated dry run using the packaged Python and Rust executables. Uninstall checks verify removal of shortcuts and executables. The hosted runner is Windows Server, so these checks do not certify an interactive Windows 11 desktop.

## Packaging

`packaging/build-msi.ps1` builds `Freefall-<version>-x64.msi` (WiX 5, pinned):
the release client in `bin\` (added to PATH), a standalone CPython in
`brain\python\` checked against the SHA-256 you pass, the brain installed into
it from this checkout with the hash-locked CPython 3.12 dependencies in `packaging/windows-runtime.txt` (win_amd64 wheels only), and
`freefall-brain.cmd` to start it on loopback. No path of the build machine
ships: the client is built with `--remap-path-prefix` for the checkout and
the cargo home, pip installs with `--no-compile`, `direct_url.json` and the
`Scripts\` launchers are removed, byte-code is compiled once with
`python -B -m compileall -f -s <stage> -p brain\python --invalidation-mode unchecked-hash`,
the brain runs with `-B`, and the build fails if any staged file still names
the checkout, the stage folder or the cargo home. It builds a file; it does
not sign, upload or publish. The `windows-msi` CI job runs it when the
`FREEFALL_PY_URL` and `FREEFALL_PY_SHA256` repository variables are set.

```
pwsh clients/windows/packaging/build-msi.ps1 -PythonUrl <install_only archive URL> -PythonSha256 <hex>
```
