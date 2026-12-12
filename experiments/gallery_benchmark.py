"""Two-node (Alice <-> Bob) benchmark on the 16-image gallery, in multi-process TCP mode.

Alice and Bob are separate OS processes; Bob's process receives only heralds,
correction bits and his own measurement results (never the norm or pixels).

    python experiments/gallery_benchmark.py
"""
from __future__ import annotations

import csv
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from qimtel.distributed import load_image, run_network  # noqa: E402
from qimtel.readout import psnr, ssim  # noqa: E402

SHOTS = {2: 512, 4: 1024, 8: 2048, 16: 4096}
MANIFEST = json.loads((ROOT / "gallery" / "manifest.json").read_text())
OUT = ROOT / "experiments" / "results" / "gallery"


def one(args):
    k, e, F = args
    path = ROOT / "gallery" / f"{e['id']}.png"
    r = run_network(e["side"], 1, SHOTS[e["side"]], F, str(path), port=8100 + k, seed=k)
    ref = load_image(str(path), e["side"])
    img = np.array(r["image"])
    bob_in = r["stats"]["traffic"]["Bob"]
    return {"image": e["id"], "side": e["side"], "link_F": F, "shots": r["shots"],
            "psnr": round(psnr(ref, img), 2), "ssim": round(ssim(ref, img), 3) if e["side"] >= 8 else "",
            "bob_rpc_calls": bob_in["rpc_calls"], "bytes_to_bob_kib": round(bob_in["bytes_out"] / 1024, 1),
            "image_like_messages_to_bob": bob_in.get("image_like_messages", 0),
            "amplitude_uploads_from_alice": r["stats"]["traffic"]["Alice"].get("amplitude_messages_in", 0),
            "seconds": round(r["wall_seconds"], 1), "_img": r["image"]}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    jobs = [(k, e, F) for k, (e, F) in enumerate((e, F) for F in (1.0, 0.97) for e in MANIFEST)]
    with ProcessPoolExecutor(4) as ex:
        rows = list(ex.map(one, jobs))
    (OUT / "images.json").write_text(json.dumps({f"{r['image']}|{r['link_F']}": r["_img"] for r in rows}))
    for r in rows:
        r.pop("_img")
    with open(ROOT / "experiments" / "results" / "gallery_two_node.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for r in rows:
        print(r)
    # figure: original vs Bob (F=1 and F=0.97) for all 16 images
    imgs = json.loads((OUT / "images.json").read_text())
    fig, axes = plt.subplots(6, 8, figsize=(11, 8.6))
    for k, e in enumerate(MANIFEST):
        r0, c0 = (k // 8) * 3, k % 8
        ref = load_image(str(ROOT / "gallery" / f"{e['id']}.png"), e["side"])
        for j, (im, t) in enumerate([(ref, f"{e['name']} {e['side']}x{e['side']}"),
                                     (np.array(imgs[f"{e['id']}|1.0"]), "Bob, F=1"),
                                     (np.array(imgs[f"{e['id']}|0.97"]), "Bob, F=0.97")]):
            ax = axes[r0 + j, c0]
            ax.imshow(im, cmap="gray", vmin=0, vmax=255, interpolation="nearest")
            ax.set_xticks([])
            ax.set_yticks([])
            ax.set_title(t, fontsize=7)
    fig.tight_layout()
    fig.savefig(ROOT / "experiments" / "figures" / "gallery_two_node.png")


if __name__ == "__main__":
    main()
