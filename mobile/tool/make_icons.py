"""Builds every app icon from branding/icon_source.png (1024 x 1024, the hexagon runner on a dark square).

Dev-only (needs Pillow); the output in branding/ is committed, and tool/apply_branding.sh copies it into the
generated android/ and ios/ folders. Run from mobile/:  python tool/make_icons.py
"""

from __future__ import annotations

import json
import math
import pathlib
from collections import deque

from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "branding" / "icon_source.png"
OUT = ROOT / "branding"
BG = "#0F1310"  # the source's background, for the adaptive icon and the splash screens
DENSITIES = {"mdpi": 1, "hdpi": 1.5, "xhdpi": 2, "xxhdpi": 3, "xxxhdpi": 4}


def ramp(v: float, lo: float, hi: float) -> float:
    return max(0.0, min(1.0, (v - lo) / (hi - lo)))


def background_mask(im: Image.Image) -> list[list[bool]]:
    """True for the dark square around the hexagon: flood fill from the edges over dark pixels."""
    w, h = im.size
    px = im.load()
    seen = [[False] * w for _ in range(h)]
    q: deque[tuple[int, int]] = deque()
    for x in range(w):
        q.extend([(x, 0), (x, h - 1)])
    for y in range(h):
        q.extend([(0, y), (w - 1, y)])
    while q:
        x, y = q.popleft()
        if not (0 <= x < w and 0 <= y < h) or seen[y][x]:
            continue
        if px[x, y][1] >= 150:  # green channel: the hexagon starts here
            continue
        seen[y][x] = True
        q.extend([(x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)])
    return seen


def cutout(im: Image.Image, bg: list[list[bool]]) -> Image.Image:
    """The hexagon mark on transparency; the anti-aliased rim keeps a soft alpha."""
    w, h = im.size
    src = im.load()
    out = Image.new("RGBA", (w, h))
    dst = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b = src[x, y]
            if bg[y][x]:
                a = ramp(g, 30, 150)
                dst[x, y] = (200, 235, 100, int(a * 255)) if a > 0 else (0, 0, 0, 0)
            else:
                dst[x, y] = (r, g, b, 255)
    return out


def silhouette(im: Image.Image, bg: list[list[bool]]) -> Image.Image:
    """White hexagon with the runner and speed lines cut out: for themed icons and the status bar."""
    w, h = im.size
    src = im.load()
    out = Image.new("RGBA", (w, h))
    dst = out.load()
    for y in range(h):
        for x in range(w):
            r, g, b = src[x, y]
            a = 0.0 if bg[y][x] else ramp(g, 110, 190) * ramp(g - r, -40, 0)
            dst[x, y] = (255, 255, 255, int(a * 255))
    return out


def fit(mark: Image.Image, canvas: int, radius_frac: float) -> Image.Image:
    """`mark` scaled so its farthest opaque pixel is radius_frac * canvas from the centre, centred on canvas."""
    w, h = mark.size
    alpha = mark.getchannel("A").load()
    cx, cy = w / 2, h / 2
    far = max(math.hypot(x - cx, y - cy) for y in range(0, h, 2) for x in range(0, w, 2) if alpha[x, y] > 128)
    scale = radius_frac * canvas / far
    size = max(1, round(w * scale))
    small = mark.resize((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    out.alpha_composite(small, ((canvas - size) // 2, (canvas - size) // 2))
    return out


def save(img: Image.Image, rel: str) -> None:
    path = OUT / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, optimize=True)


def main() -> None:
    src = Image.open(SRC).convert("RGB")
    assert src.size == (1024, 1024), src.size
    bg = background_mask(src)
    mark = cutout(src, bg)
    mono = silhouette(src, bg)

    # In-app logo (transparent) and the Play Store listing icon.
    save(fit(mark, 512, 0.5), "app/logo.png")
    save(src.resize((512, 512), Image.LANCZOS), "store/play_icon_512.png")

    res = "android/res"
    for name, d in DENSITIES.items():
        save(src.resize((round(48 * d),) * 2, Image.LANCZOS), f"{res}/mipmap-{name}/ic_launcher.png")
        # Adaptive layers are 108 dp; launchers show the middle 72 dp and keep a 66 dp circle safe; the corners sit at 29 dp so the hexagon clears the mask.
        save(fit(mark, round(108 * d), 29 / 108), f"{res}/mipmap-{name}/ic_launcher_foreground.png")
        save(fit(mono, round(108 * d), 29 / 108), f"{res}/mipmap-{name}/ic_launcher_monochrome.png")
        # Status-bar icon: 24 dp, white on transparent, 1 dp padding.
        save(fit(mono, round(24 * d), 11 / 24), f"{res}/drawable-{name}/ic_stat_looprun.png")

    # iOS: one 1024 icon (Xcode 14+ derives the rest), no alpha. Launch image: the mark at 1x/2x/3x of 120 pt.
    ios = "ios/Assets.xcassets"
    src.save(OUT / "ios_icon.tmp.png")
    save(Image.open(OUT / "ios_icon.tmp.png").convert("RGB"), f"{ios}/AppIcon.appiconset/AppIcon-1024.png")
    (OUT / "ios_icon.tmp.png").unlink()
    (OUT / ios / "AppIcon.appiconset" / "Contents.json").write_text(
        json.dumps(
            {
                "images": [
                    {"filename": "AppIcon-1024.png", "idiom": "universal", "platform": "ios", "size": "1024x1024"}
                ],
                "info": {"author": "xcode", "version": 1},
            },
            indent=2,
        )
        + "\n"
    )
    images = []
    for k in (1, 2, 3):
        name = f"LaunchImage{'' if k == 1 else f'@{k}x'}.png"
        save(fit(mark, 120 * k, 0.5), f"{ios}/LaunchImage.imageset/{name}")
        images.append({"filename": name, "idiom": "universal", "scale": f"{k}x"})
    (OUT / ios / "LaunchImage.imageset" / "Contents.json").write_text(
        json.dumps({"images": images, "info": {"author": "xcode", "version": 1}}, indent=2) + "\n"
    )
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
