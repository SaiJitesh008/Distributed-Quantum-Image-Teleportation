"""Multi-node network benchmark: 2x2, 4x4, 8x8 and 16x16 images over 2-6 node processes.

Each run starts the quantum back-end server and one OS process per node
(Alice, R1..R(h-1), Bob) talking over TCP, teleports `shots` copies of the
image, and records what Bob reconstructs, how long it took, and what crossed
the network.

    python experiments/network_benchmark.py            # full grid (~10 min on 4 cores)
    python experiments/network_benchmark.py --quick    # small smoke grid
    python experiments/network_benchmark.py --analyse  # re-make tables/figures from saved runs
"""
from __future__ import annotations

import argparse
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

from qimtel import analytics  # noqa: E402
from qimtel.distributed import load_image, run_network  # noqa: E402
from qimtel.encodings import decode_qpie, encode_qpie  # noqa: E402
from qimtel.noise import NoiseModel  # noqa: E402
from qimtel.readout import psnr, ssim  # noqa: E402

OUT = ROOT / "experiments" / "results" / "network"
FIG = ROOT / "experiments" / "figures"
IMAGE = str(ROOT / "assets" / "input_image.png")
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]
MARKERS = ["o", "s", "^", "D"]
SIZES = [2, 4, 8, 16]
SHOTS = {2: 1024, 4: 2048, 8: 4096, 16: 4096}
plt.rcParams.update({
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": "#e6e6e6", "axes.edgecolor": "#666666", "lines.linewidth": 2,
    "font.size": 10, "legend.frameon": False, "figure.dpi": 150,
})


def run_one(cfg: dict) -> dict:
    side, hops, F, shots, port = cfg["side"], cfg["hops"], cfg["F"], cfg["shots"], cfg["port"]
    path = OUT / f"run_s{side}_h{hops}_F{F}.json"
    if path.exists():
        return json.loads(path.read_text())
    res = run_network(side, hops, shots, F, IMAGE, port=port, seed=side * 100 + hops)
    res.update({"side": side, "hops": hops, "F": F})
    res.pop("eve_sample", None)
    path.write_text(json.dumps(res))
    print(f"  {side}x{side}, {hops + 1} nodes, F={F}: {res['wall_seconds']:.1f}s", flush=True)
    return res


def measure_latency(shots: int = 256) -> dict:
    """Clean timing: one network at a time (the main grid runs 4 in parallel)."""
    path = OUT / "latency.json"
    if path.exists():
        return json.loads(path.read_text())
    lat = {}
    port = 7900
    for side in SIZES:
        for hops in (1, 2, 3, 4, 5):
            r = run_network(side, hops, shots, 1.0, IMAGE, port=port)
            port += 1
            lat[f"{side}_{hops + 1}"] = 1000 * r["seconds"] / shots
            print(f"  latency {side}x{side}, {hops + 1} nodes: {lat[f'{side}_{hops + 1}']:.1f} ms/copy", flush=True)
    path.write_text(json.dumps(lat))
    return lat


def model_psnr(side: int, hops: int, F: float, shots: int, mitigate: bool, seeds: int = 30) -> float:
    """Mean PSNR the product-channel model predicts for this configuration."""
    from qimtel.readout import teleport_and_measure

    ref = load_image(IMAGE, side)
    enc = encode_qpie(ref)
    vals = []
    for s in range(seeds):
        r = teleport_and_measure(enc, shots, hops, NoiseModel(F), mode="fast", seed=1000 + s, mitigate=mitigate)
        img = r.image_mitigated if (mitigate and r.image_mitigated is not None) else r.image
        vals.append(psnr(ref, img))
    return float(np.mean(vals))


def metrics(res: dict, lat: dict) -> dict:
    side, hops, F, shots = res["side"], res["hops"], res["F"], res["shots"]
    ref = load_image(IMAGE, side)
    enc = encode_qpie(ref)
    n = enc.num_qubits
    p_ideal = np.abs(enc.amplitudes) ** 2
    p_hat = np.array(res["counts"]) / shots
    img = np.array(res["image"])
    q = analytics.flip_probability(analytics.analytic_channel(NoiseModel(F), hops)) if F < 1 else 0.0
    img_mit = decode_qpie(analytics.invert_bitflip(p_hat, q), side, enc.side_info) if q > 0 else img
    ch = analytics.analytic_channel(NoiseModel(F), hops)
    traffic = res["stats"]["traffic"]
    return {
        "image": f"{side}x{side}", "side": side, "qubits": n, "nodes": hops + 1, "hops": hops,
        "link_F": F, "shots": shots,
        "psnr_raw": round(psnr(ref, img), 2),
        "psnr_mitigated": round(psnr(ref, img_mit), 2),
        "ssim_raw": round(ssim(ref, img), 3) if side >= 8 else "",
        "classical_fidelity": round(float(np.sum(np.sqrt(p_hat * p_ideal))) ** 2, 4),
        "expected_state_fidelity": round(analytics.image_fidelity(enc.amplitudes, ch), 4),
        "bit_flip_q": round(q, 4),
        "ebits": res["stats"]["resources"]["ebits"],
        "swaps": res["stats"]["resources"]["swaps"],
        "classical_bits": res["stats"]["resources"]["classical_bits"],
        "classical_pixel_bits": side * side * 8,
        "peak_live_qubits": res["stats"]["resources"]["peak_live_qubits"],
        "rpc_calls": sum(t["rpc_calls"] for t in traffic.values()),
        "tcp_kib": round(sum(t["bytes_in"] + t["bytes_out"] for t in traffic.values()) / 1024, 1),
        "model_psnr_raw": round(model_psnr(side, hops, F, shots, False), 2),
        "model_psnr_mitigated": round(model_psnr(side, hops, F, shots, True), 2) if F < 1 else "",
        "ms_per_copy_serial": round(lat[f"{side}_{hops + 1}"], 2),
        "wall_seconds": round(res["wall_seconds"], 1),
        "eve_fraction_ones": round(res["eve_fraction_ones"], 4),
    }


def analyse(runs: list[dict], lat: dict) -> list[dict]:
    rows = sorted((metrics(r, lat) for r in runs), key=lambda r: (r["side"], r["link_F"], r["nodes"]))
    with open(OUT.parent / "network_benchmark.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    by = {(r["side"], r["link_F"], r["nodes"]): r for r in rows}
    runs_by = {(r["side"], r["F"], r["hops"] + 1): r for r in runs}
    nodes = sorted({r["nodes"] for r in rows})

    # Fig 1: quality vs number of nodes
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    for ax, F in zip(axes, (1.0, 0.97)):
        for i, side in enumerate(SIZES):
            ys = [by[(side, F, k)]["psnr_raw"] for k in nodes if (side, F, k) in by]
            ax.plot(nodes[:len(ys)], ys, color=COLORS[i], marker=MARKERS[i], label=f"{side}x{side} raw")
            ym = [by[(side, F, k)]["model_psnr_raw"] for k in nodes if (side, F, k) in by]
            ax.plot(nodes[:len(ym)], ym, color=COLORS[i], ls=":", lw=1)
            if F < 1:
                ym = [by[(side, F, k)]["psnr_mitigated"] for k in nodes if (side, F, k) in by]
                ax.plot(nodes[:len(ym)], ym, color=COLORS[i], ls="--", lw=1.2)
        ax.set_xlabel("Nodes on the path (Alice + repeaters + Bob)")
        ax.set_title(("Perfect links" if F == 1 else "Link fidelity 0.97 (dashed = noise-inverted)")
                     + "; dotted = model prediction", fontsize=8)
        ax.set_xticks(nodes)
    axes[0].set_ylabel("PSNR of Bob's image (dB)")
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "net_psnr_vs_nodes.png")
    plt.close(fig)

    # Fig 2: latency per teleported copy
    fig, ax = plt.subplots(figsize=(5.2, 3.6))
    for i, side in enumerate(SIZES):
        ys = [by[(side, 1.0, k)]["ms_per_copy_serial"] for k in nodes if (side, 1.0, k) in by]
        ax.plot(nodes[:len(ys)], ys, color=COLORS[i], marker=MARKERS[i], label=f"{side}x{side} ({2 * int(np.log2(side))} qubits)")
    ax.set_xlabel("Nodes on the path")
    ax.set_ylabel("Wall-clock ms per teleported copy")
    ax.set_title("One network at a time, all processes on one 4-core machine", fontsize=8)
    ax.set_xticks(nodes)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "net_latency_vs_nodes.png")
    plt.close(fig)

    # Fig 3: convergence with copies, 6-node path
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8), sharey=True)
    for ax, F in zip(axes, (1.0, 0.97)):
        for i, side in enumerate(SIZES):
            r = runs_by.get((side, F, max(nodes)))
            if not r:
                continue
            ref = load_image(IMAGE, side)
            enc = encode_qpie(ref)
            q = analytics.flip_probability(analytics.analytic_channel(NoiseModel(F), r["hops"])) if F < 1 else 0
            xs, ys = [], []
            for k, c in sorted(r["snapshots"].items(), key=lambda kv: int(kv[0])):
                p = np.array(c) / int(k)
                if q > 0:
                    p = analytics.invert_bitflip(p, q)
                xs.append(int(k))
                ys.append(psnr(ref, decode_qpie(p, side, enc.side_info)))
            ax.plot(xs, ys, color=COLORS[i], marker=MARKERS[i], label=f"{side}x{side}")
        ax.set_xscale("log", base=2)
        ax.set_xlabel("Copies teleported so far")
        ax.set_title(f"{max(nodes)} nodes, " + ("perfect links" if F == 1 else "F = 0.97, noise-inverted"), fontsize=9)
    axes[0].set_ylabel("PSNR of Bob's image (dB)")
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "net_convergence.png")
    plt.close(fig)

    # Fig 4: what Bob actually gets
    cols = [("Alice's image", None), ("2 nodes, F=1", (1.0, 2)), ("6 nodes, F=1", (1.0, 6)),
            ("6 nodes, F=0.97 raw", (0.97, 6)), ("6 nodes, F=0.97 inverted", ("mit", 6))]
    fig, axes = plt.subplots(len(SIZES), len(cols), figsize=(9, 7.6))
    for i, side in enumerate(SIZES):
        ref = load_image(IMAGE, side)
        enc = encode_qpie(ref)
        for j, (title, key) in enumerate(cols):
            ax = axes[i, j]
            if key is None:
                im = ref
            elif key[0] == "mit":
                r = runs_by.get((side, 0.97, key[1]))
                q = analytics.flip_probability(analytics.analytic_channel(NoiseModel(0.97), r["hops"]))
                im = decode_qpie(analytics.invert_bitflip(np.array(r["counts"]) / r["shots"], q), side, enc.side_info)
            else:
                im = np.array(runs_by[(side, key[0], key[1])]["image"])
            ax.imshow(im, cmap="gray", vmin=0, vmax=255, interpolation="nearest")
            ax.set_xticks([])
            ax.set_yticks([])
            if i == 0:
                ax.set_title(title, fontsize=8)
            if j == 0:
                ax.set_ylabel(f"{side}x{side}", fontsize=9)
    fig.tight_layout()
    fig.savefig(FIG / "net_reconstructions.png")
    plt.close(fig)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--analyse", action="store_true")
    ap.add_argument("--workers", type=int, default=3)
    a = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    if not a.analyse:
        hops_list = [1, 5] if a.quick else [1, 2, 3, 4, 5]
        cfgs = []
        port = 7600
        for side in SIZES:
            for F in (1.0, 0.97):
                for hops in hops_list:
                    shots = SHOTS[side] // (8 if a.quick else 1)
                    cfgs.append({"side": side, "hops": hops, "F": F, "shots": shots, "port": port})
                    port += 1
        cfgs.sort(key=lambda c: -c["side"] * c["hops"])  # longest first
        with ProcessPoolExecutor(a.workers) as ex:  # one backend server per process (no shared GIL)
            list(ex.map(run_one, cfgs))
    lat = measure_latency(32 if a.quick else 256)
    runs = [json.loads(p.read_text()) for p in sorted(OUT.glob("run_*.json"))]
    rows = analyse(runs, lat)
    for r in rows:
        print({k: r[k] for k in ("image", "nodes", "link_F", "shots", "psnr_raw", "model_psnr_raw",
                                 "psnr_mitigated", "model_psnr_mitigated", "ms_per_copy_serial")})


if __name__ == "__main__":
    main()
