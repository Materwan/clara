# Android app

Part: Island. Map of this slice: [codebase-map.md](../codebase-map.md).

## Findings

### AND-1 [medium] [perf] Keystore decryption on the main thread for every `isPaired` / `hasClara` / `hasComputer` read
- Where: `app/AppModel.kt:419` (`val isPaired get() = store.loadPairing() != null || store.loadClara() != null`), `:422` (`hasClara`), `:425` (`hasComputer`); callers in composition: `MainActivity.kt:399` (Home body), `ui/SettingsScreens.kt:224,237`, `ui/ClaraUi.kt:76,117,131,142`, `ui/PairConfirm.kt:29`; on every push: `AppModel.kt:380` (`glance()` called from `pushGlance()`); `app/DictationActivity.kt:34`. The cost is in `app/SecureStore.kt` (`key()` re-opens `KeyStore.getInstance("AndroidKeyStore")` + `load(null)`, then `unseal()` builds a `Cipher` and decrypts).
- What: these are computed properties, not cached values. Each read hits the Keystore daemon (IPC) and does an AES-GCM decrypt of the stored blob. Home recomposes on every state change (sessions, approvals, link state), and `pushGlance()` runs on every session/state/approval/usage change.
- Impact: avoidable IPC and decryption on the UI thread many times a minute while an agent works; jank on slow Keystores and extra battery on a phone that is on all day. It also means a transient Keystore failure right after boot makes `isPaired` read false for that frame (`unseal` returns null and keeps the blob), so Home can briefly show the pairing screen.
- Fix: keep two booleans in `AppModel` (`hasClara`, `hasComputer`) set from `resume()`, `pair()`, `connectClara()`, `unpair()`, `forgetClara()`; read those in composition and in `glance()`.

### AND-2 [medium] [bug] "Share to Coucou" on a freshly started process says "not paired"
- Where: `app/ShareActivity.kt:26,35` (`model.chatTabState`), `app/AppModel.kt:110` (`var mode ... Mode.NONE`), `:269-271` (`ChatController(... paired = { mode == Mode.PAIRED } ...)`), `core/ChatTab.kt` (`!paired -> NOT_PAIRED`); `resume()` is only called from `MainActivity.kt:163`, `app/LinkService.kt:26`, `AppModel.kt:633`.
- What: `ShareActivity` is the first code in a cold process. `AppModel` starts with `mode = NONE` and nothing calls `resume()` before `ShareDraft.decide(..., model.chatTabState)`, so the result is `NOT_PAIRED` and the user gets the toast `share_not_paired`, even though the phone is paired. The draft is dropped.
- Impact: after Android kills the process (memory pressure, OEM task killer, app update), the first share to Clara fails with a wrong message. It works only when the foreground service or an earlier launch already resumed the model.
- Fix: call `model.resume()` at the top of `ShareActivity.onCreate` and decide from `model.hasComputer || model.hasClara` (stored pairing) instead of the live `mode`, as the code's own comment says a paired but unreachable computer keeps the draft.

### AND-3 [medium] [security] FLAG_SECURE does not cover the diff sheet, the session screen, history or the Home panels
- Where: `MainActivity.kt:226-235` (`SecureScreens.needed(...)` + `window.addFlags(FLAG_SECURE)`), `core/SecureScreens.kt` (`screen == CHAT || SCAN || (HOME && pairing) || approvalSheetShown || questionSheetShown || pairConfirmShown || claraSheetShown`), `ui/DiffSheet.kt:55` (`DiffSheet(model)` is composed at `MainActivity.kt:226` and is not an input of `needed`).
- What: the secure set is pairing, chat, approval, question, confirm and address sheets. `DiffSheet` shows up to 200 lines of what an agent changed in a file (`Protocol.MAX_DIFF_LINES`), which can include secrets that were added to config or source files; `Screen.SESSION` shows the agent's steps and last message; `Screen.HISTORY`, `RecentPanel`, `ServicesPanel` (Stripe/GitHub cards), `UsagePanel` and `RecapPanel` show other private numbers. None of these sets FLAG_SECURE, so screenshots, screen recording and the recents thumbnail are allowed while they are up. The diff sheet is more sensitive than the chat the code does protect.
- Impact: a screenshot, a screen-sharing session or a recents card exposes file contents from the computer. The flag is dropped as soon as the diff sheet is the only thing open.
- Fix: add `diffState != DiffState.Idle` (and `Screen.SESSION`, `Screen.HISTORY` if wanted) to `SecureScreens.needed` and to its test.

### AND-4 [low] [security] Allow is available while the command is collapsed; the only other copy of the command is the lock prompt's subtitle
- Where: `ui/Sheets.kt` (`var showCommand by remember(...) { mutableStateOf(false) }`; the Allow `PillButton` is enabled once `armed`, whether or not the command was shown), `MainActivity.kt:345` (`BiometricGate.confirm(this, ..., "${r.tool}: ${r.command}", ...)`), `app/BiometricGate.kt` (`setSubtitle(subtitle)`).
- What: the sheet shows only "Wants to run a command" and a note about origin until "Show exact command" is tapped. Allow does not require that tap. The doc comment relies on "always repeated by the lock prompt", but the prompt gets the command (up to 500 characters) in `setSubtitle`, which system UIs ellipsize to one or two lines. From the notification or pill Allow (`LaunchActivity` to `approve`) the prompt appears at once on top of the sheet.
- Impact: a user can Allow after reading only a clipped head of a command; for a command under 500 characters the dangerous part may be after the visible part. This is the designed trade-off (SafeText, "never blind" claim), but the claim depends on OEM rendering of the subtitle. Clara's own requests are protected by the 500-character cut (the long ones cannot be allowed here).
- Fix: use `setDescription` (multi-line) for the command, and/or expand the command box automatically (or require it to have been opened) before Allow is enabled for requests of "shell" type.

### AND-5 [low] [security] `ShareDraft.clean` strips only five invisible characters
- Where: `core/ShareDraft.kt:58` (`ch.isISOControl() || ch == ' ' || ch == ' ' || ch == '‮' || ch == '‭' || ch == '​'`). Also used on dictated text, `core/DictationPlan.kt:75`.
- What: other bidi controls (U+202A-202C, U+2066-2069, U+200E/F), zero-width joiners (U+200C/D), U+2060, U+FEFF and the Unicode tag block (U+E0000-E007F) pass through. `ShareActivity` is exported and puts the text in the chat box as if typed.
- Impact: another app or a web page can share a text with a hidden instruction (tag characters render as nothing). The user reads a harmless text, sends it, and Clara's model reads the hidden part in a conversation that is not marked as untrusted. The approval gate still applies to dangerous tools.
- Fix: drop everything in the categories Cf (format) and Co/Cn, and the tag block, not a hand list.

### AND-6 [low] [bug] Wake-up lost when the screen comes on or the network changes during a poll (same pattern in both links)
- Where: `link/ClaraLink.kt:135` (`var pause = if (screenOn) pollMs else idlePollMs` computed before the calls) and `:166-167` (`wake.drainPermits()` then `wake.tryAcquire(pause, ...)`); `link/LinkClient.kt:325-326` (same `drainPermits` then `tryAcquire(wait)`); `ClaraLink.setScreenOn`/`retryNow` (`:105-116`) only `release()` a permit.
- What: a permit released while a request is in flight is discarded by `drainPermits()`. The pause length was chosen at the top of the loop, so a screen that came on during a poll still waits the 20 s idle pause.
- Impact: "the screen coming on polls at once" (CLAUDE.md) fails for the poll that is running at that instant (a few percent of screen-on events); the same loss affects `retryNow()` after a network change while the HUD link is inside a connect attempt, which then waits out the backoff (up to 30 s).
- Fix: compute `pause` after the calls and drain permits before them (or use a flag/`Condition` instead of a counting semaphore).

### AND-7 [low] [bug] A stopped `ClaraLink` can still report to the hub (stale poll thread)
- Where: `link/ClaraLink.kt:89-103` (`stop()`: sets `running=false`, interrupts, then `setState(DISCONNECTED)`), `:131-168` (no `running` check between `onReachable()` `:141-144`, `pollApprovals()` `:145`, `pollQuestions()` `:146`, `publish()` `:147`); `link/LinkHub.kt` (`replace()` assigns the new link and then calls `old?.stop()`; `SourceListener` is per `LinkSource`, not per link instance).
- What: `http.call` is not interruptible, so a poll that is mid-request when `stop()` runs finishes its sequence and calls the listener afterwards. Because the listener is shared per source, the stale call lands in the hub as if it came from the new link.
- Impact: after changing Clara's address or forgetting her, one stale `onState(CONNECTED)`, `onApproval` or `onSessions` from the old server can mark the new link connected, or show an approval whose `decide()` can no longer be answered (the new link does not know its fingerprint, so the app says "no longer pending").
- Fix: pass the listener a per-instance wrapper that ignores calls once `running` is false (or check `running` after each HTTP call in `pollLoop`).

### AND-8 [low] [bug] Sockets are not closed when the TLS handshake fails
- Where: `link/LinkClient.kt:108-119` (`PinnedTls.connector`: `tls.startHandshake()` can throw and neither `raw` nor `tls` is closed), `link/WebSocket.kt:378-388` (`defaultSocket`: same, and `open()` calls `sockets(...)` at `:357`, outside its `try`). Contrast `link/Discovery.kt:233-248` (`PinnedProbe` closes `raw` in `finally`).
- What: a failed handshake (certificate mismatch after the desktop regenerated its certificate, an unreachable relay behind a captive portal) leaks the connected socket until finalization. The reconnect loop retries with a backoff of at most 30 s.
- Impact: slow file-descriptor and memory growth while the desktop is unreachable or the pin no longer matches; `CloseGuard` warnings in logs.
- Fix: wrap the handshake in `try { ... } catch (e: Throwable) { runCatching { tls.close() }; throw e }` in both places.

### AND-9 [low] [bug] A finished dictation thread can wipe the next dictation's buffer
- Where: `app/DictationService.kt:94` (`pcm.clear()` in `begin()`) and `:159` (`pcm.clear()` in the old thread's `finally`); `core/Dictation.kt:50` ("Used from one thread at a time"); `machine.sent()` at `:171` and `machine.failed()` at `:176` make the machine inactive before the old thread reaches `:159`.
- What: after `sent()`/`failed()` the machine is no longer active, so a tap on Dictate runs `begin()` on the main thread while the old thread still does `deliver()`/`showDictation()` and then clears the single shared `PcmBuffer`. The new recorder thread is appending at the same time (`ArrayList` modified from two threads, `size` reset to 0).
- Impact: a corrupted or truncated recording (or an exception that ends in "Dictation failed") when the user starts a new dictation within the few milliseconds to tens of milliseconds the old one needs to deliver. Rare, but nothing guards it.
- Fix: give each dictation its own `PcmBuffer` (create it in `begin()` and pass it to the thread) instead of a field.

### AND-10 [low] [bug] Poll and event threads catch only I/O failures; a runtime exception kills the app
- Where: `link/ClaraLink.kt:148-164` (`pollLoop` catches `Unauthorized` and `ClaraFailure` only), `:eventsLoop` (catches `ClaraFailure`), `:runChat` (catches `ClaraFailure`, `IOException`), `link/LinkClient.kt:298-303` (`loop` catches `SocketTimeoutException`, `IOException`, `InterruptedException`); `app/CoucouApp.kt` installs no default uncaught-exception handler; `link/ClaraApi.kt:30` (`cleanToken` accepts any non-whitespace, non-ISO-control character, including non-ASCII and zero-width ones) and `:ClaraHttp.open` (`c.setRequestProperty("Authorization", "Bearer ${endpoint.token}")`).
- What: every link thread is a daemon thread whose uncaught exception kills the process (CLAUDE.md says a raw `IOException` did exactly that). Only `IOException`-derived failures are caught. Anything else (an `IllegalArgumentException` from the HTTP stack, a bug in a listener callback or in `ClaraMap`) ends the thread with a process crash, and `LinkService` is `START_STICKY`, so the crash repeats at every restart while the saved state is unchanged.
- Impact: the one reachable trigger I can name is a pasted token that contains a non-ASCII or zero-width character: whether Android's HTTP stack then throws `IllegalArgumentException` from `setRequestProperty` is not confirmed (see Unconfirmed). Independent of that trigger, there is no safety net.
- Fix: catch `Exception` in the three loops (report as `ClaraFailure.Net`) and restrict `cleanToken` to printable ASCII.

### AND-11 [low] [security] Clara link: bearer token only protected by system CAs, redirects followed, `http://` accepted
- Where: `link/ClaraApi.kt:20-26` (`ClaraEndpoint.clean` accepts `http://`), `:ClaraHttp.open` and `:upload` (no `instanceFollowRedirects = false`, no pinning), `ClaraUi.kt:58` (placeholder `https://...`), debug manifest `usesCleartextTraffic="true"`.
- What: the Clara token is the `phone` token with `--approvals all`, i.e. it can approve anything Clara asks. It is sent as a bearer over a normal TLS connection verified by the system trust store (no pin, unlike the HUD link). `HttpURLConnection` follows same-protocol redirects by default and, on Android 11-12's bundled OkHttp 2.x, keeps request headers (including `Authorization`) across hosts (unconfirmed, see below). A release build refuses cleartext (target 35 default, no `networkSecurityConfig`), but the address sheet still accepts an `http://` address and stores the token; every call then fails as "unreachable" with no explanation.
- Impact: a mis-issued public certificate or a redirect from a compromised reverse proxy or Tailscale funnel exposes a full-power approval token. The `http://` case is a UX bug in release builds.
- Fix: `c.instanceFollowRedirects = false` in `ClaraHttp`; reject `http://` in `ClaraEndpoint.clean` unless `BuildConfig.DEBUG`; optionally pin Clara's certificate or her Tailscale hostname.

### AND-12 [low] [security] The Clara token is not bound to the screen lock, and the Allow check has no cryptographic binding
- Where: `app/SecureStore.kt` (`KeyGenParameterSpec.Builder(...)` has no `setUserAuthenticationRequired(true)`), `app/BiometricGate.kt` (`authenticate(CancellationSignal(), ...)` without a `CryptoObject`), `AppModel.kt:785` (`link?.decide(...)` uses the stored token directly).
- What: the biometric prompt is a UI gate; the token that can allow any Clara approval is decryptable by any code running in the app's process without the user's lock. The check can be skipped by anything that calls `AppModel.decide`.
- Impact: only matters on a rooted or instrumented phone, or with a bug that reaches `decide(..., allow = true)` (today `MainActivity` and `AppModel.decide` are the only callers; `LaunchActivity` is not exported). Noted because "Allow needs the lock" is a stated guarantee.
- Fix: optional: wrap the token with a Keystore key that needs user authentication and unwrap it with the `CryptoObject` from the prompt; or use a token scoped to approvals only when the phone link is in use.

### AND-13 [low] [bug] Camera can stay bound if the scan screen is left before the camera provider is ready
- Where: `ui/ScanScreen.kt:217-276` (`DisposableEffect(owner)`): `future.addListener({ ... p.bindToLifecycle(owner, ...) }, context.mainExecutor)` at `:224-269` does not check `done`; `onDispose` (`:270-275`) sets `done`, calls `analysis?.clearAnalyzer()` and `provider?.unbindAll()` (both still null) and `executor.shutdown()`.
- What: if the user backs out while `ProcessCameraProvider.getInstance` is still resolving (first use is slow), the listener runs after `onDispose` and binds preview and analysis to the activity lifecycle with a shut-down analyzer executor.
- Impact: the camera stays open (green dot) until the activity stops, and frames are rejected by the dead executor.
- Fix: check `done.get()` at the start of the listener and return without binding.

### AND-14 [low] [bug] A Deny tapped when the link is momentarily down is dropped with no answer sent
- Where: `app/AppModel.kt:785-795` (`val ok = link?.decide(...) ?: false`; `if (!ok) { message = ...; removeApproval(fingerprint) }`), `link/ClaraLink.kt` `decide()` (`if (state != LinkState.CONNECTED) return false`), `app/Notifications.kt:407-412` (`ActionReceiver` calls `model.decide(fp, allow = false)`).
- What: when the link is not connected (or the process was just recreated and `link` is null) the Deny cannot be sent, but the card and notification are removed and only an in-app message (not visible from a notification) says so.
- Impact: the user believes the request was refused; on Clara it stays pending (it ends by timeout, which is a refusal, so this fails safe). It is a silent failure, not a hole.
- Fix: keep the card and notification when `decide` returns false, or retry after reconnect.

### AND-15 [low] [perf] Polling cost: three requests per tick, no backoff while Clara is unreachable
- Where: `link/ClaraLink.kt:135,138,145-146,153-167`, `:25-40` (constants 3 s / 20 s / 30 s).
- What: each tick makes three sequential HTTP calls (`/v1/admin/status`, `/v1/approvals?status=pending`, `/v1/questions`) even with the screen off, where only approvals and questions matter for the user and pushed events arrive on the SSE stream. Failures keep the same interval (5 s connect timeout + pause), with no backoff; only a refused token slows to 30 s. The SSE stream stays open all day.
- Impact: constant radio use on a phone that is on all day; with Clara's computer off the phone keeps trying every 3 s (screen on) or 20 s (screen off). In Doze the timed wait is deferred, so the numbers are best case.
- Fix: skip the status call when the screen is off, and double the pause after consecutive failures (cap about 2 minutes).

### AND-16 [low] [duplicate] Parallel code that can drift
- `ClaraLink` and `LinkClient` re-implement the same machinery: start/stop with a daemon thread and an executor (`ClaraLink.kt:80-103`, `LinkClient.kt:175-194`); wake semaphore + `drainPermits` + `tryAcquire` backoff (`ClaraLink.kt:166-167`, `LinkClient.kt:325-326`, with the AND-6 race in both); decide with claim/restore and "give back" (`ClaraLink.kt` `decide`/`giveBack`, `LinkClient.kt:219-240`); `exec` vs `queue` helpers that submit to the writer executor and swallow rejection; and the pending-approval `ApprovalBook` use.
- TLS socket setup is written three times with the same protocol filter (`enabledProtocols = ... "TLSv1.3" || "TLSv1.2"`): `link/LinkClient.kt:108-119`, `link/Discovery.kt:231-249`, `link/WebSocket.kt:378-388`.
- `ClaraHttp.open` (`link/ClaraApi.kt`, JSON call/stream) and `ClaraHttp.upload` repeat the URL/header/timeout setup instead of sharing one builder.
- `Intent(this, MainActivity::class.java).addFlags(NEW_TASK or SINGLE_TOP or CLEAR_TOP)` appears in `app/LaunchActivity.kt`, `app/ShareActivity.kt:38-40`, `app/DictationAssist.kt` (`DictationAssistSettings`), `app/DictationService.kt:185` and `app/Notifications.kt` (`open`).
- Kotlin vs TypeScript mapping (`link/ClaraMap.kt` vs `src/source/clara-map.ts`, tied only by the shared fixture): `ClaraMap.line` (`:196-203`) returns "" for a generic title ("Reminder"/"Notification") with no text, while TS `eventText` returns `text || title` (the title); `ClaraMap.approval` (`:81`) uses `ifBlank` (whitespace counts as empty) where TS `mapApproval` uses `||` (whitespace-only is kept); the constants `FRESH_MS` (2 min), `CATEGORIES`, the `GENERIC` regex, `origin`/`originOf` and the event-type list exist twice. The phone also caps the summary at 500 (`ClaraMap.COMMAND_MAX = 500`), a constant that must match the HUD's own 500-character cut for the `truncated` flag (`Protocol.kt` doc comment); that one is not shared in code.
- Fix: share one reconnect/wake helper between the links; one `TlsSockets.pinned(...)` function; one `mainActivityIntent(context)` helper; add the two edge cases above to `clara.json` so the fixture test pins them.

## Unconfirmed

- Android `setRequestProperty` and non-ASCII tokens (AND-10): confirm by calling `ClaraHttp.call` with a token containing U+200B on a device; if it throws `IllegalArgumentException`, AND-10 becomes medium (a pasted token with an invisible character crash-loops the app).
- Cross-host redirects keep `Authorization` (AND-11): confirm with a test server that answers 302 to another host on an Android 11 or 12 emulator and look at the second request's headers.
- BiometricPrompt subtitle clipping (AND-4): confirm on a few OEM devices with a 500-character command; the AOSP prompt limits the subtitle to a few lines.
- `pollApprovals` on a token that may not read approvals: `ClaraLink.kt:145` only tolerates a 403 for questions (`pollQuestions`), not for approvals. If the server answers a non-401 4xx to `GET /v1/approvals` for a token with `approvals: none`, the status call succeeds (state CONNECTED, `misses = 0`) then the approvals call throws every tick: `publish()` is never reached, Clara's pill never appears and no message is shown. Confirm by reading what the server returns for such a token (`src/clara/api`, token scope handling).
- Approvals offered again at every wake (`ClaraLink.retryNow()` calls `forgetExpired()`, `:105-109`): after 120 s the app drops an approval, and each later screen-on or alarm re-offers a still-pending one as a new heads-up notification that can light the screen (`Notifications.showApproval` + `wakeScreen`). This is documented as intended ("offered again"); check whether it is wanted for requests that stay pending for hours.
- Dictation from the lock screen: `res/xml/dictation_interaction.xml` sets `supportsLaunchVoiceAssistFromKeyguard="true"` and `DictationActivity` has `showWhenLocked="true"`, so with Clara chosen as the assistant a dictation can start on a locked phone and, when Clara's automatic sending is on for the phone, start a (tainted) Clara turn. Check `android/README.md` "Dictation" and `docs/DECISIONS.md` for whether this was decided.
- The IslandOverlay pill (`ui/IslandOverlay.kt`, `TYPE_APPLICATION_OVERLAY`) is outside the activity window so FLAG_SECURE cannot apply; it shows only `SafeText` labels, so I did not treat it as a defect.

## Not covered

- `mochi/` drawing code (told to skip) and the sound/QR decoder internals (`scan/QrDecoder.kt`, `sound/*`).
- Not read line by line: `link/Diagnostics.kt`, `link/LinkHealth.kt`, `link/Reconnect.kt`, `link/DemoLink.kt`, `core/WidgetData.kt`, the nine widget classes and their layouts, `ui/ChatScreen.kt`, `ui/SettingsScreens.kt`, `ui/SessionScreen.kt`, `TextIds.kt`, `core/UserSettings.kt`, the i18n files and the `app/*Store.kt` helpers. I only grepped them for threads, clipboard, file writes, sharing and PendingIntents (all PendingIntents are `FLAG_IMMUTABLE`; no `FLAG_MUTABLE`; no external storage, `FileProvider` or cache-directory writes; no file is written for audio).
- Dead-code checks (grep for unused functions) and the exact Rust-side 500-character limit could not be done: the Bash tool failed with EDQUOT on the temp volume in the last part of the session, so the second half of the review used only the Read tool.
- The Rust HUD side of the phone link (`src-tauri/src/phone_link/`), `src/claude/phone*.ts` and the server's `/v1/dictation`, `/v1/approvals` handlers belong to other slices.
- Nothing was built or run: no Gradle, no emulator, no JVM tests.
