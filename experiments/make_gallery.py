"""Build the demo gallery: 4 different real photographs at each of 2x2, 4x4, 8x8 and 16x16.

Sources are scikit-image's bundled sample images (public domain / CC0 or freely
licensed; see gallery/manifest.json). Each is converted to grey, centre- or
subject-cropped to a square and downsampled with area averaging.

    python experiments/make_gallery.py
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import skimage.data as d
from PIL import Image
from skimage.color import rgb2gray, rgba2rgb

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "gallery"

# size -> list of (name, loader, crop box as fractions (top, left, side) or None for centre)
PLAN = {
    16: [("cameraman", d.camera, None, "CC0 (Lav Varshney)"),
         ("cat", d.chelsea, (0.0, 0.25, 0.75), "CC0 (Stefan van der Walt)"),
         ("horse", d.horse, None, "public domain silhouette (openclipart)"),
         ("coffee", d.coffee, (0.0, 0.1, 1.0), "CC0 (Rachel Michetti)")],
    8: [("rocket", d.rocket, (0.0, 0.3, 1.0), "SpaceX photo, public domain (CC0)"),
        ("phantom", d.shepp_logan_phantom, None, "Shepp-Logan phantom (synthetic medical test image)"),
        ("coins", d.coins, (0.0, 0.0, 1.0), "Brooklyn Museum, no known copyright"),
        ("moon", d.moon, None, "public domain")],
    4: [("retina", d.retina, None, "Wikimedia Commons, CC BY-SA 3.0 (Häggström)"),
        ("clock", d.clock, None, "CC0 (Stefan van der Walt)"),
        ("text", d.text, None, "Wikipedia, public domain"),
        ("hubble", d.hubble_deep_field, None, "NASA/ESA Hubble, public domain")],
    2: [("checkerboard", d.checkerboard, (0.0, 0.0, 0.25), "synthetic calibration image"),
        ("page", d.page, (0.0, 0.0, 0.6), "scanned page, public domain"),
        ("brick", d.brick, None, "CC0 (Stefan van der Walt)"),
        ("grass", d.grass, None, "CC0 (Stefan van der Walt)")],
}


def to_gray(a: np.ndarray) -> np.ndarray:
    a = np.asarray(a)
    if a.ndim == 3 and a.shape[2] == 4:
        a = rgba2rgb(a)
    if a.ndim == 3:
        a = rgb2gray(a)
    a = a.astype(float)
    if a.max() <= 1.0:
        a = a * 255.0
    return a


def crop(a: np.ndarray, box) -> np.ndarray:
    h, w = a.shape
    s = min(h, w)
    if box is None:
        t, l = (h - s) // 2, (w - s) // 2
    else:
        s = int(min(h, w) * box[2])
        t, l = int(h * box[0]), int(w * box[1])
        t, l = min(t, h - s), min(l, w - s)
    return a[t:t + s, l:l + s]


def main():
    manifest = []
    for side, items in PLAN.items():
        (OUT / str(side)).mkdir(parents=True, exist_ok=True)
        for name, loader, box, lic in items:
            g = crop(to_gray(loader()), box)
            small = np.asarray(Image.fromarray(g.clip(0, 255).astype(np.uint8)).resize((side, side), Image.BOX), float)
            lo, hi = small.min(), small.max()  # auto-levels so low-contrast photos stay readable
            if hi > lo:
                small = (small - lo) / (hi - lo) * 235 + 10
            small = Image.fromarray(small.round().astype(np.uint8))
            small.save(OUT / str(side) / f"{name}.png")
            arr = np.asarray(small, float)
            manifest.append({"id": f"{side}/{name}", "side": side, "name": name, "source": loader.__name__,
                             "license": lic, "contrast_std": round(float(arr.std()), 1)})
            print(f"{side}x{side} {name}: std {arr.std():.1f}")
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    main()
