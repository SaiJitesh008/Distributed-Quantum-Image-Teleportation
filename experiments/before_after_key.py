"""Before vs after the classical key, for all 16 gallery images.

Bob measures his qubits *uncorrected* (detector clicks), then applies the
classical correction bits (XOR with the X-frame). This renders the original,
the image from clicks alone ("before key") and the corrected image ("after
key"), with PSNR and SSIM.

    python experiments/before_after_key.py
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from PIL import Image  # noqa: E402

from qimtel.encodings import decode_qpie, encode_qpie  # noqa: E402
from qimtel.network import run_image_teleportation  # noqa: E402
from qimtel.readout import psnr, ssim  # noqa: E402

SHOTS = {2: 512, 4: 1024, 8: 2048, 16: 4096}


def main(hops: int = 1, seed: int = 0):
    manifest = json.loads((ROOT / "gallery" / "manifest.json").read_text())
    rng = np.random.default_rng(seed)
    rows, panels = [], []
    for e in manifest:
        side = e["side"]
        img = np.asarray(Image.open(ROOT / "gallery" / f"{e['id']}.png").convert("L"), float)
        enc = encode_qpie(img)
        n = enc.num_qubits
        before, after = np.zeros(2**n), np.zeros(2**n)
        for _ in range(SHOTS[side]):
            frames: list = []
            net, reg = run_image_teleportation(enc.amplitudes, hops, seed=int(rng.integers(2**63)), frames=frames)
            raw = 0
            for q in reg:
                raw = (raw << 1) | net.measure("Bob", q)
            xmask = 0
            for x, _ in frames:
                xmask = (xmask << 1) | x
            before[raw] += 1
            after[raw ^ xmask] += 1
        b_img = decode_qpie(before / before.sum(), side, enc.side_info)
        a_img = decode_qpie(after / after.sum(), side, enc.side_info)
        row = {"image": e["name"], "side": side, "copies": SHOTS[side],
               "psnr_before_key": round(psnr(img, b_img), 2), "psnr_after_key": round(psnr(img, a_img), 2),
               "ssim_before_key": round(ssim(img, b_img), 3) if side >= 8 else "",
               "ssim_after_key": round(ssim(img, a_img), 3) if side >= 8 else "",
               "distinct_outcomes_before": int((before > 0).sum()), "outcomes_possible": 2**n}
        rows.append(row)
        panels.append((e, img, b_img, a_img, row))
        print(row, flush=True)
    with open(ROOT / "experiments" / "results" / "before_after_key.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    fig, axes = plt.subplots(8, 6, figsize=(10.5, 15.5))
    for k, (e, img, b_img, a_img, row) in enumerate(panels):
        r, c = k // 2, (k % 2) * 3
        extra = lambda key: f", SSIM {row[key]}" if row[key] != "" else ""  # noqa: E731
        for j, (im, title) in enumerate([
            (img, f"{e['name']} {e['side']}x{e['side']}\nAlice's original"),
            (b_img, f"BEFORE key (clicks only)\nPSNR {row['psnr_before_key']} dB{extra('ssim_before_key')}"),
            (a_img, f"AFTER key (corrected)\nPSNR {row['psnr_after_key']} dB{extra('ssim_after_key')}"),
        ]):
            ax = axes[r, c + j]
            ax.imshow(im, cmap="gray", vmin=0, vmax=255, interpolation="nearest")
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_title(title, fontsize=7)
    fig.suptitle("What Bob sees before and after applying the classical correction key (2 nodes, perfect links)",
                 fontsize=10, y=0.995)
    fig.tight_layout(rect=(0, 0, 1, 0.985))
    fig.savefig(ROOT / "experiments" / "figures" / "before_after_key.png", dpi=150)


if __name__ == "__main__":
    main()
