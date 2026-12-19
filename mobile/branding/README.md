# Branding: app icon

Chosen icon: "s1", a runner with speed lines on a soft lime hexagon, dark background (2026-12-19).

| Path | What |
| --- | --- |
| `source/foreground.svg`, `background.svg` | Android adaptive layers (108 dp canvas; foreground kept inside the 66 dp safe zone) |
| `source/monochrome.svg` | Android 13+ themed icon (hexagon with the runner cut out; the system tints it) |
| `source/icon_full.svg` | Both layers as a launcher shows them (used for iOS, legacy Android and the store) |
| `android/res/` | mipmaps for every density + `mipmap-anydpi-v26/ic_launcher*.xml` |
| `ios/AppIcon.appiconset/` | single 1024 px icon, opaque (Xcode 14+ single-size set) |
| `store/play_icon_512.png` | Play Console app icon |

`tool/bootstrap.sh` copies `android/res` and the iOS icon set into the generated scaffolds on every run.
After editing an SVG run `python3 branding/generate.py` (needs Pillow and Playwright with Chromium) and commit the output.
