#!/usr/bin/env bash
# Small patches on top of the generated Android scaffold. Argument: path to android/.
set -euo pipefail
ANDROID_DIR="${1:-$(cd "$(dirname "$0")/.." && pwd)/android}"
GRADLE=""
for f in "$ANDROID_DIR/app/build.gradle.kts" "$ANDROID_DIR/app/build.gradle"; do
  if [ -f "$f" ]; then GRADLE="$f"; break; fi
done
if [ -z "$GRADLE" ]; then
  echo "patch_android: no app/build.gradle(.kts) found in $ANDROID_DIR" >&2
  exit 1
fi
# maplibre_gl, flutter_foreground_task and geolocator all work with minSdk 24.
# Replace "minSdk = flutter.minSdkVersion" / "minSdkVersion flutter.minSdkVersion" with minSdk 24.
sed -i -E 's/minSdk(Version)?[[:space:]]*=?[[:space:]]*flutter\.minSdkVersion/minSdk = 24/' "$GRADLE"
echo "patch_android: patched $GRADLE"
grep -n "minSdk" "$GRADLE" || true

# Debug builds only: allow plain-HTTP to the local dev server (emulator -> http://10.0.2.2:8000).
# Android 9+ blocks cleartext traffic otherwise and the app shows "Network error". The release
# build is unaffected (this file lives in src/debug/ and is only merged into debug builds).
DEBUG_MANIFEST="$ANDROID_DIR/app/src/debug/AndroidManifest.xml"
mkdir -p "$(dirname "$DEBUG_MANIFEST")"
cat > "$DEBUG_MANIFEST" <<'XML'
<manifest xmlns:android="http://schemas.android.com/apk/res/android">
    <!-- Debug only: lets the app reach the dev API over http:// -->
    <uses-permission android:name="android.permission.INTERNET" />
    <application android:usesCleartextTraffic="true" />
</manifest>
XML
echo "patch_android: wrote debug manifest with usesCleartextTraffic ($DEBUG_MANIFEST)"

# Debug builds (and the unpatched release build type, which the template signs with the debug config) sign with
# the shared TEST key in tool/testkey/, so every machine and CI produce the same certificate and Google sign-in
# needs only one SHA-1 on the OAuth Android client. Store releases are re-pointed at the real key by
# tool/patch_signing.sh (release-android.yml). See tool/testkey/README.md.
TEST_MARK="looprun-test-signing"
if grep -q "$TEST_MARK" "$GRADLE"; then
  echo "patch_android: test signing already set"
else
  if [ "$(grep -c -E '^    buildTypes \{' "$GRADLE")" -ne 1 ]; then
    echo "patch_android: expected exactly one 'buildTypes {' in $GRADLE; the Flutter template changed. Update this script." >&2
    exit 1
  fi
  TMP_GRADLE="$(mktemp)"
  awk -v mark="$TEST_MARK" '
    /^    buildTypes \{/ {
      print "    // " mark ": debug builds use the shared test key (added by mobile/tool/patch_android.sh)"
      print "    signingConfigs {"
      print "        getByName(\"debug\") {"
      print "            storeFile = file(\"../../tool/testkey/looprun-test.p12\")"
      print "            storePassword = \"looprun-test\""
      print "            keyAlias = \"looprun-test\""
      print "            keyPassword = \"looprun-test\""
      print "        }"
      print "    }"
      print ""
    }
    { print }
  ' "$GRADLE" > "$TMP_GRADLE"
  cat "$TMP_GRADLE" > "$GRADLE"
  rm -f "$TMP_GRADLE"
  echo "patch_android: debug signing uses tool/testkey/looprun-test.p12"
fi
