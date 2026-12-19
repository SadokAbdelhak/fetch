# FETCH for Android

Independent native Android edition of **FETCH** built with **Kotlin**, **Jetpack Compose**, **Material 3**, **Room**, **DataStore**, **WorkManager**, **Coil**, and **`youtubedl-android`** (embedded `yt-dlp`, `FFmpeg`, `FFprobe`, and `aria2c`).

Everything belonging to the Android version lives strictly inside `android/`. The Windows/PC version in the parent directory is completely separate and untouched.

---

## Project Structure

```text
android/
├── app/
│   ├── build.gradle.kts                 # App module, signing config, ABIs, R8 release settings
│   ├── proguard-rules.pro
│   └── src/
│       ├── main/
│       │   ├── AndroidManifest.xml
│       │   ├── java/com/fetch/downloader/
│       │   │   ├── FetchApplication.kt              # Async initialization of yt-dlp, FFmpeg, Aria2c, channels, queue
│       │   │   ├── MainActivity.kt                  # Navigation shell, Drawer, Share Intent, Clipboard check, Themes
│       │   │   ├── core/
│       │   │   │   ├── data/
│       │   │   │   │   ├── FetchDatabase.kt         # Room DB: download_history, link_history, download_queue, sync_*
│       │   │   │   │   └── SettingsRepository.kt    # DataStore persistence for theme, folders, limits & rules
│       │   │   │   ├── files/
│       │   │   │   │   └── SmartFileManager.kt      # SmartNamer, AutoOrganizer, MediaStore/SAF storage, DuplicateDetector
│       │   │   │   ├── media/
│       │   │   │   │   ├── MediaEngine.kt           # Platform extraction/analysis, cache, download & playlist support
│       │   │   │   │   ├── BrokenLinkChecker.kt     # Rate-limited URL availability checker
│       │   │   │   │   ├── FFmpegRunner.kt          # Direct runner for embedded libffmpeg.so & libffprobe.so
│       │   │   │   │   └── MediaToolsEngine.kt      # Media Inspector, Converter, Frame Preview, Trimmer & Compressor
│       │   │   │   ├── model/Models.kt              # Platform enums, format/analysis models, DownloadSpec, formatters
│       │   │   │   ├── notifications/NotificationHelper.kt
│       │   │   │   ├── platform/PlatformDetector.kt # URL validation, normalization & platform routing
│       │   │   │   ├── queue/
│       │   │   │   │   ├── DownloadQueueManager.kt  # Concurrency slots, pause/resume/cancel/retry/reorder, batch
│       │   │   │   │   └── FetchDownloadWorker.kt   # WorkManager foreground service worker + per-download speed split
│       │   │   │   └── sync/
│       │   │   │       ├── SyncCrypto.kt            # P-256 ECDH + HKDF-SHA256 + AES-256-GCM E2EE + key/pairing storage
│       │   │   │       └── FetchSyncManager.kt      # Hybrid LAN/Cloud Relay client, WebSocket push, QR/code pairing & queue
│       │   │   └── ui/
│       │   │       ├── components/                  # Icons, cards, badges, banners, AndroidFileOpener
│       │   │       ├── screens/                     # Home, Platform, Queue, Batch, History, Links, Tools, Sync, Settings, Notifications
│       │   │       └── theme/FetchTheme.kt          # Claude-inspired, Classy, Minimal, Dark, Midnight
│       │   └── res/                                 # App icons, splash screen theme, FileProvider XML
│       └── test/java/com/fetch/downloader/          # JVM unit tests
├── gradle/libs.versions.toml
├── keystore/                                        # Local release keystore (.jks, gitignored)
├── keystore.properties                              # Local signing credentials (gitignored)
├── keystore.properties.example                      # Template for release signing config
└── build.gradle.kts / settings.gradle.kts / gradlew.bat
```

---

## Release APK Location

After building, the signed installable APK is output to:

```text
android/app/build/outputs/apk/release/app-release.apk
```

---

## How to Install the APK on Your Android Phone

### Option A — Direct Phone Install (No PC Required After Transfer)
1. Copy `android/app/build/outputs/apk/release/app-release.apk` to your phone (USB transfer, Google Drive, local share, etc.).
2. Open your phone's **Files** app and tap `app-release.apk`.
3. If Android prompts *"For your security, your phone currently isn't allowed to install unknown apps from this source"*, tap **Settings** and enable **Allow from this source** for your file manager.
4. Tap **Install**, then launch **FETCH**.
5. Grant **Notifications** permission when prompted (Android 13+) to view live background download progress and completion alerts.

### Option B — Install Over USB with ADB
```powershell
adb install -r android\app\build\outputs\apk\release\app-release.apk
```

> **Minimum Android Version:** Android 8.0 (API 26)
> **Requirements:** Standalone APK — no Python, Termux, or Android Studio needed on the phone.

---

## Building Future APK Versions

### Prerequisites
- **JDK 25** (for example Android Studio's JBR at `C:\Program Files\Android\Android Studio\jbr`)
- **Android SDK** (`compileSdk 37.0`, `build-tools 36.0.0`, configured in `android/local.properties` via `sdk.dir=...`)

### Signing Key Preservation (Important for Updates)
Release builds are signed using `android/keystore.properties` pointing to `android/keystore/fetch-release.jks`.
- **Never commit** `keystore/*.jks`, `keystore/*.keystore`, or `keystore.properties` to Git (all are excluded in `android/.gitignore`).
- **Back up both** `fetch-release.jks` and your keystore/key passwords to a secure offline backup or password manager.
- Android rejects updating an installed app in place if a newer APK is signed with a different key. Reusing the exact same keystore (and incrementing `versionCode` / `versionName` in `android/app/build.gradle.kts`) allows seamless updates over existing installs.

### Build & Test Commands
From `android/`:

```powershell
$env:JAVA_HOME = "C:\Program Files\Android\Android Studio\jbr"

# Run JVM unit tests
.\gradlew.bat testDebugUnitTest

# Build signed release APK
.\gradlew.bat assembleRelease
```

---

## Desktop-to-Android Differences & Platform Constraints

All core PC capabilities were implemented natively for Android where the OS permits. A few mechanisms work differently due to Android platform rules:

1. **Scoped Storage instead of Windows Portable Mode**
   - Android sandboxes each app's private storage and restricts arbitrary filesystem paths.
   - Instead of a portable `data/` folder beside an `.exe`, FETCH stores its SQLite database (`fetch.db`), DataStore preferences, and metadata cache in Android's persistent app-private storage, and saves downloads to public **`Downloads/FETCH/`** via `MediaStore` (or any user-selected folder via Android's Storage Access Framework `OpenDocumentTree`).
   - *Data loss warning:* Uninstalling the app removes app-private Room databases and DataStore settings unless backed up, whereas saved media files in `Downloads/FETCH/` remain on device storage.

2. **Background Clipboard Detection**
   - Starting in Android 10 (API 29), background apps cannot silently read the system clipboard.
   - FETCH checks the clipboard automatically when the app regains window focus (`onWindowFocusChanged`) and prompts gently in-app to analyze a detected supported link (without ever downloading automatically). Android's system **Share** sheet (`ACTION_SEND`) is also registered so sharing a link from YouTube, TikTok, Instagram, X, Facebook, or Reddit opens directly inside FETCH.

3. **Drag and Drop**
   - Android only supports drag-and-drop across apps on large screens, tablets, or split-screen/windowed mode. FETCH supports Compose `dragAndDropTarget` on the Home and Platform screens for URL text drops, paired with native file pickers (`OpenDocument` / `OpenMultipleDocuments` / `OpenDocumentTree`) for local Media Tools.

4. **Embedded Runtime & Binary Size**
   - Bundling self-contained Python + `yt-dlp` + `FFmpeg`/`FFprobe` + `aria2c` across `armeabi-v7a`, `arm64-v8a`, `x86`, and `x86_64` produces a universal APK (~223 MB) with zero external runtime dependencies.

5. **Public & Authorized Media Only**
   - Private posts, DRM-protected streams, or login-gated content are not bypassed. TikTok watermark-free streams are offered only when a clean non-watermarked stream is legitimately present in extracted metadata.

6. **FETCH Sync (QR Scanning & Cloud Relay)**
   - **QR Camera Scanning**: Uses `zxing-android-embedded` with runtime `CAMERA` permission (declared optional so camera-less devices remain supported), plus 6-character pairing codes for manual entry.
   - **Hybrid Transport**: Attempts direct local LAN HTTP delivery first when a paired peer advertises reachable LAN addresses on the same network, falling back automatically to the E2EE WebSocket/REST cloud relay (`sync-backend/`) across different networks.
   - **Relay URL**: Defaults to `https://fetch-sync-relay.onrender.com` and can be changed anytime inside the **FETCH Sync** screen (for self-hosted `sync-backend/` instances or `http://127.0.0.1:8787` during `adb reverse` testing).
