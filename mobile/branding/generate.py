"""Regenerates every launcher icon from branding/source/*.svg.
Needs Python with Pillow and Playwright (Chromium). Run: python3 branding/generate.py (from mobile/)."""
import json, pathlib, shutil
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).resolve().parent
SRC, OUT = HERE / 'source', HERE
DENS = {'mdpi': 1, 'hdpi': 1.5, 'xhdpi': 2, 'xxhdpi': 3, 'xxxhdpi': 4}

def render(svg, png, transparent, size=1024):
    with sync_playwright() as p:
        b = p.chromium.launch(); pg = b.new_page(viewport={'width': size, 'height': size})
        pg.goto(svg.as_uri()); pg.screenshot(path=str(png), omit_background=transparent); b.close()

def main():
    tmp = HERE / '.render'; tmp.mkdir(exist_ok=True)
    render(SRC / 'foreground.svg', tmp / 'fg.png', True)
    render(SRC / 'background.svg', tmp / 'bg.png', False)
    render(SRC / 'monochrome.svg', tmp / 'mono.png', True)
    render(SRC / 'icon_full.svg', tmp / 'full.png', False)
    fg, bg, mono = (Image.open(tmp / n).convert('RGBA') for n in ('fg.png', 'bg.png', 'mono.png'))
    full = Image.open(tmp / 'full.png').convert('RGB')

    res = OUT / 'android' / 'res'
    if res.exists(): shutil.rmtree(res)
    for d, k in DENS.items():
        m = res / f'mipmap-{d}'; m.mkdir(parents=True)
        s = round(108 * k)                      # adaptive layers are 108 dp
        for name, im in (('foreground', fg), ('background', bg), ('monochrome', mono)):
            im.resize((s, s), Image.LANCZOS).save(m / f'ic_launcher_{name}.png')
        s = round(48 * k)                       # legacy icons (API < 26) are 48 dp
        legacy = full.resize((s * 4, s * 4), Image.LANCZOS)
        for name, shape in (('ic_launcher', 'square'), ('ic_launcher_round', 'circle')):
            mask = Image.new('L', legacy.size, 0); dr = ImageDraw.Draw(mask)
            if shape == 'circle': dr.ellipse((0, 0, *legacy.size), fill=255)
            else: dr.rounded_rectangle((0, 0, *legacy.size), radius=legacy.size[0] * .2, fill=255)
            im = legacy.convert('RGBA'); im.putalpha(mask)
            im.resize((s, s), Image.LANCZOS).save(m / f'{name}.png')
    any26 = res / 'mipmap-anydpi-v26'; any26.mkdir()
    xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
           '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
           '    <background android:drawable="@mipmap/ic_launcher_background"/>\n'
           '    <foreground android:drawable="@mipmap/ic_launcher_foreground"/>\n'
           '    <monochrome android:drawable="@mipmap/ic_launcher_monochrome"/>\n'
           '</adaptive-icon>\n')
    for n in ('ic_launcher.xml', 'ic_launcher_round.xml'): (any26 / n).write_text(xml)

    ios = OUT / 'ios' / 'AppIcon.appiconset'
    if ios.exists(): shutil.rmtree(ios)
    ios.mkdir(parents=True)
    full.save(ios / 'AppIcon-1024.png')        # opaque, no alpha (App Store rule)
    (ios / 'Contents.json').write_text(json.dumps({
        'images': [{'filename': 'AppIcon-1024.png', 'idiom': 'universal', 'platform': 'ios', 'size': '1024x1024'}],
        'info': {'author': 'xcode', 'version': 1}}, indent=2) + '\n')

    store = OUT / 'store'; store.mkdir(exist_ok=True)
    full.resize((512, 512), Image.LANCZOS).save(store / 'play_icon_512.png')
    shutil.rmtree(tmp)

if __name__ == '__main__':
    main()
