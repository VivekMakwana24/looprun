#!/usr/bin/env bash
# Copies the app icon and splash from branding/ (made by tool/make_icons.py, committed) into the generated
# android/ and ios/ folders, which are gitignored. Called by tool/bootstrap.sh; safe to run repeatedly.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
B="$HERE/branding"
BG="#FF0F1310" # the icon's dark background

# ---------------------------------------------------------------- Android
RES="$HERE/android/app/src/main/res"
if [ -d "$RES" ]; then
  cp -R "$B/android/res/." "$RES/"
  rm -f "$RES"/mipmap-*/ic_launcher_round.png

  mkdir -p "$RES/mipmap-anydpi-v26" "$RES/values" "$RES/drawable" "$RES/drawable-v21" \
    "$RES/values-v31" "$RES/values-night-v31"
  cat > "$RES/mipmap-anydpi-v26/ic_launcher.xml" <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background android:drawable="@color/looprun_icon_background" />
    <foreground android:drawable="@mipmap/ic_launcher_foreground" />
    <monochrome android:drawable="@mipmap/ic_launcher_monochrome" />
</adaptive-icon>
XML
  cat > "$RES/values/looprun_colors.xml" <<XML
<?xml version="1.0" encoding="utf-8"?>
<resources>
    <color name="looprun_icon_background">$BG</color>
</resources>
XML
  # Splash before Flutter draws (Android 11 and lower): the mark on the dark background.
  for d in drawable drawable-v21; do
    cat > "$RES/$d/launch_background.xml" <<'XML'
<?xml version="1.0" encoding="utf-8"?>
<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
    <item android:drawable="@color/looprun_icon_background" />
    <item>
        <bitmap android:gravity="center" android:src="@mipmap/ic_launcher_foreground" />
    </item>
</layer-list>
XML
  done
  # Android 12+ draws its own splash from the adaptive icon; give it the same background, day and night.
  for d in values-v31 values-night-v31; do
    parent="@android:style/Theme.Light.NoTitleBar"
    [ "$d" = "values-night-v31" ] && parent="@android:style/Theme.Black.NoTitleBar"
    cat > "$RES/$d/looprun_splash.xml" <<XML
<?xml version="1.0" encoding="utf-8"?>
<resources>
    <style name="LaunchTheme" parent="$parent">
        <item name="android:windowBackground">@drawable/launch_background</item>
        <item name="android:windowSplashScreenBackground">@color/looprun_icon_background</item>
        <item name="android:windowSplashScreenAnimatedIcon">@mipmap/ic_launcher</item>
    </style>
</resources>
XML
  done
  echo "apply_branding: Android icons and splash written"
else
  echo "apply_branding: no $RES, skipping Android"
fi

# ---------------------------------------------------------------- iOS
ASSETS="$HERE/ios/Runner/Assets.xcassets"
if [ -d "$HERE/ios/Runner" ]; then
  mkdir -p "$ASSETS"
  rm -rf "$ASSETS/AppIcon.appiconset" "$ASSETS/LaunchImage.imageset"
  cp -R "$B/ios/Assets.xcassets/." "$ASSETS/"
  STORY="$HERE/ios/Runner/Base.lproj/LaunchScreen.storyboard"
  if [ -f "$STORY" ]; then
    # The template's white launch background becomes the icon's dark green-black (0F1310).
    perl -pi -e 's/<color key="backgroundColor" red="1" green="1" blue="1" alpha="1"([^>]*)\/>/<color key="backgroundColor" red="0.0588" green="0.0745" blue="0.0627" alpha="1"$1\/>/' "$STORY"
  fi
  echo "apply_branding: iOS icon and launch image written"
fi
