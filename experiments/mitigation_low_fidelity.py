"""Why exact noise inversion failed in the real two-laptop run at F=0.90 over 6 nodes, and the fix.

At q = 0.256 the exact inverse multiplies shot noise by (1-2q)^-8 = 310 for a 16x16 image, so with
4,096 copies it produces speckle (4-5 dB). This compares, on all 16 gallery images, the corrected
histogram, the exact inverse, discrepancy-stopped IBU and the noise-adaptive rule now used by the app.
Uses the product-channel lemma (exact) for speed: counts ~ Multinomial(shots, BSC_q^{(x)n}(p)).
"""
import csv
import json
import pathlib
import sys

import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qimtel.analytics import (analytic_channel, apply_bitflip, flip_probability, ibu_bitflip,  # noqa: E402
                              invert_bitflip, mitigate_bitflip)
from qimtel.noise import NoiseModel  # noqa: E402
from qimtel.readout import psnr  # noqa: E402

SHOTS = {2: 512, 4: 1024, 8: 2048, 16: 4096}
CONDS = [(0.97, 1), (0.97, 2), (0.95, 3), (0.90, 1), (0.90, 3), (0.90, 5)]
REPS = 5


def score(img, p):
    v = np.sqrt(np.clip(p, 0, None))
    rec = np.clip(v / np.linalg.norm(v) * np.linalg.norm(img), 0, 255).reshape(img.shape)
    return psnr(img, rec)


def main():
    man = json.load(open(ROOT / "gallery/manifest.json"))
    rng = np.random.default_rng(2026)
    rows = []
    for F, h in CONDS:
        q = flip_probability(analytic_channel(NoiseModel(link_fidelity=F), h))
        for side in (2, 4, 8, 16):
            acc = {"corrected": [], "exact": [], "ibu": [], "adaptive": []}
            method = ""
            for e in (m for m in man if m["side"] == side):
                img = np.asarray(Image.open(ROOT / "gallery" / f"{e['id']}.png").convert("L"), float)
                p = (img.ravel() / np.linalg.norm(img)) ** 2
                for _ in range(REPS):
                    c = rng.multinomial(SHOTS[side], apply_bitflip(p, q)).astype(float)
                    acc["corrected"].append(score(img, c / c.sum()))
                    acc["exact"].append(score(img, invert_bitflip(c / c.sum(), q)))
                    acc["ibu"].append(score(img, ibu_bitflip(c, q)[0]))
                    pa, method = mitigate_bitflip(c, q)
                    acc["adaptive"].append(score(img, pa))
            row = {"F": F, "nodes": h + 1, "q": round(q, 3), "side": side, "shots": SHOTS[side],
                   **{k: round(float(np.mean(v)), 2) for k, v in acc.items()},
                   "adaptive_method": method.split(" (")[0]}
            rows.append(row)
            print(row)
    out = ROOT / "experiments/results/mitigation_low_fidelity.csv"
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    main()
