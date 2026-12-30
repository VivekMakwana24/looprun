#!/usr/bin/env bash
# Generates the android/ Gradle scaffold and the ios/ Xcode scaffold with `flutter create`, then re-applies our
# AndroidManifest.xml and runs tool/patch_android.sh. Safe to run repeatedly.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

MANIFEST="$HERE/android/app/src/main/AndroidManifest.xml"
cp "$MANIFEST" "$TMP/AndroidManifest.looprun.xml"

mkdir "$TMP/gen"
( cd "$TMP/gen" && flutter create --org app.looprun --project-name looprun --platforms android,ios . )

mkdir -p "$HERE/android"
cp -R "$TMP/gen/android/." "$HERE/android/"
cp "$TMP/AndroidManifest.looprun.xml" "$MANIFEST"

bash "$HERE/tool/patch_android.sh" "$HERE/android"

# iOS scaffold (gitignored, like android/). Copied only when missing so local edits to Info.plist
# (GIDClientID / URL scheme) are never overwritten; delete ios/ and re-run to regenerate it.
# maplibre_gl needs iOS 15.5, the template sets 13.0.
if [ ! -d "$HERE/ios" ]; then
  cp -R "$TMP/gen/ios" "$HERE/ios"
  echo "bootstrap: added ios/"
fi
perl -pi -e 's/IPHONEOS_DEPLOYMENT_TARGET = 1[0-4]\.\d+;/IPHONEOS_DEPLOYMENT_TARGET = 15.5;/g' \
  "$HERE/ios/Runner.xcodeproj/project.pbxproj"
# Background location and the permission texts (keeps your own Info.plist edits).
python3 "$HERE/tool/patch_ios.py" "$HERE/ios/Runner/Info.plist"
# The run on the lock screen and in the Dynamic Island: adds the RunActivity widget extension.
python3 "$HERE/tool/patch_ios_live_activity.py" "$HERE/ios"

# App icon, themed icon, status-bar icon and splash, from branding/ (committed).
bash "$HERE/tool/apply_branding.sh"

# Android Studio / IntelliJ project files. Without the Dart module file the IDE does not
# treat lib/ as part of the project and refuses to run lib/main.dart ("Entrypoint isn't
# within the current project"). Only copied when missing, so the user's own IDE settings
# are never overwritten. Delete .idea/ and looprun.iml and re-run to regenerate them.
for f in looprun.iml .idea; do
  if [ -e "$TMP/gen/$f" ] && [ ! -e "$HERE/$f" ]; then
    cp -R "$TMP/gen/$f" "$HERE/$f"
    echo "bootstrap: added IDE file $f"
  fi
done
echo "bootstrap done: now run 'flutter pub get'"
