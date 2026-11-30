# Ruko for Android (Capacitor 8)

The Android app is the same Ruko web UI (`../frontend`) wrapped in a native WebView. It talks to a Ruko server over HTTP(S), because Whisper and the clone check run on the server.
The voice flow is the same as the web app: the mic records with `getUserMedia` + `MediaRecorder` and the server's Whisper transcribes it (Android WebView has no usable speech recognition). Replies are spoken with server TTS.

* **Permissions:** `RECORD_AUDIO` + `MODIFY_AUDIO_SETTINGS`. Capacitor grants the WebView mic only when both are granted.
* **Server address:** defaults to `http://10.0.2.2:8000`, which is your PC as seen from the Android emulator. If the server can't be reached, the app opens **Settings** (Home → "सर्वर · Server"). Enter your laptop's Wi-Fi address there, e.g. `http://192.168.1.20:8000`. Cleartext HTTP is allowed for this demo build (`res/xml/network_security_config.xml`).
* **CORS:** the server allows `https://localhost`, which is the WebView's origin, by default. Change it with `RUKO_CORS`.

## Run the server so the phone can reach it
```bash
cd ..            # repo root
PORT=8000 ./run.sh                 # binds 0.0.0.0:8000
```

## Build the debug APK
Requirements: Node 20+, JDK 21, and the Android SDK (platform 36 + build-tools 36). Tested with Temurin 21.0.13, cmdline-tools 13114758, Gradle 8.14.3 (downloaded by the wrapper).
```bash
cd mobile
npm install
RUKO_API=http://192.168.1.20:8000 npm run sync     # copies ../frontend to www/, writes the default server into www/config.js, runs `cap sync`
export JAVA_HOME=/path/to/jdk-21 ANDROID_HOME=/path/to/android-sdk
echo "sdk.dir=$ANDROID_HOME" > android/local.properties
cd android && ./gradlew assembleDebug
# -> android/app/build/outputs/apk/debug/app-debug.apk
adb install -r app/build/outputs/apk/debug/app-debug.apk
```
If you have no SDK yet:
```bash
sdkmanager --licenses
sdkmanager "platform-tools" "platforms;android-36" "build-tools;36.0.0"
```
Or open `mobile/android` in Android Studio and press Run.

The launcher icons and splash are generated from Ruko's own SVG by `python assets-src/make_icons.py`, which needs Playwright + Chrome and Pillow.

## What was tested
* `./gradlew assembleDebug` succeeds. `aapt2` confirms package `in.ruko.app`, targetSdk 36, and the RECORD_AUDIO / MODIFY_AUDIO_SETTINGS / INTERNET permissions.
* The `www/` bundle was served from its own origin in Chrome at 390×844 with the native flag on (`scripts/mobile_web_check.py`), 9/9 checks:
  * an unreachable server falls back to Settings, and a saved server persists;
  * the clone note goes to HOLD, then to cancelled after the family taps "not me", all over CORS;
  * the genuine note plus a "haan" recorded with MediaRecorder from the fake mic is released;
  * the family dashboard works cross-origin;
  * there are no console errors.
* **Not tested:** a run on a real device or emulator. The emulator hung at boot on our build machine (nested virtualisation).
