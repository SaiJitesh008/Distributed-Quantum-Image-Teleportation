"""Reproduce every number and figure in docs/paper.md.

    python experiments/run_all.py            # full run (~5-10 min on a laptop)
    python experiments/run_all.py --quick    # smoke run

Outputs: experiments/results/*.json|csv and experiments/figures/*.png
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from qimtel import analytics, security  # noqa: E402
from qimtel.distributed import load_image  # noqa: E402
from qimtel.encodings import encode_frqi, encode_neqr, encode_qpie  # noqa: E402
from qimtel.network import run_image_teleportation  # noqa: E402
from qimtel.noise import NoiseModel  # noqa: E402
from qimtel.qhed import distributed_edge_detection  # noqa: E402
from qimtel.readout import psnr, ssim, teleport_and_measure  # noqa: E402

RES = ROOT / "experiments" / "results"
FIG = ROOT / "experiments" / "figures"
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]  # validated categorical order
MARKERS = ["o", "s", "^", "D"]
plt.rcParams.update({
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.color": "#e6e6e6", "grid.linewidth": 0.8, "axes.edgecolor": "#666666",
    "axes.labelcolor": "#191919", "xtick.color": "#666666", "ytick.color": "#666666",
    "lines.linewidth": 2, "lines.markersize": 6, "font.size": 10, "legend.frameon": False,
    "figure.dpi": 150,
})


def images(side: int) -> dict[str, np.ndarray]:
    y, x = np.mgrid[0:side, 0:side]
    checker = (((x // max(side // 4, 1)) + (y // max(side // 4, 1))) % 2) * 205.0 + 25
    return {
        "diamond": load_image(str(ROOT / "assets" / "diamond_16x16.png"), side),
        "photo": load_image(str(ROOT / "assets" / "input_image.png"), side),
        "checker": checker,
    }


def write_csv(name: str, rows: list[dict]) -> None:
    with open(RES / f"{name}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


# --------------------------------------------------------------------- E1 --
def e1_equivalence(quick: bool) -> list[dict]:
    """Fast (product-channel) read-out reproduces the faithful protocol."""
    shots = 600 if quick else 4000
    rows = []
    img = images(8)["diamond"]
    enc = encode_qpie(img)
    for hops in (1, 2, 3):
        for F in (1.0, 0.95, 0.9):
            noise = NoiseModel(link_fidelity=F)
            t = time.time()
            a = teleport_and_measure(enc, shots, hops, noise, mode="faithful", seed=hops)
            t_faith = time.time() - t
            p_model = analytics.apply_bitflip(np.abs(enc.amplitudes) ** 2, a.flip_q)
            tv = 0.5 * np.abs(a.counts / shots - p_model).sum()
            # reference: TV between two independent samples of the model itself
            ref = np.random.default_rng(9).multinomial(shots, p_model / p_model.sum()) / shots
            tv_ref = 0.5 * np.abs(ref - p_model).sum()
            rows.append({"hops": hops, "F": F, "shots": shots, "tv_faithful_vs_model": round(tv, 4),
                         "tv_sampling_floor": round(tv_ref, 4),
                         "faithful_seconds": round(t_faith, 2),
                         "peak_live_qubits": a.resources["peak_live_qubits"]})
    write_csv("e1_equivalence", rows)
    return rows


# --------------------------------------------------------------------- E2 --
def e2_fidelity(quick: bool) -> dict:
    img = images(16)["diamond"]
    psi = encode_qpie(img).amplitudes
    Fs = np.linspace(0.85, 1.0, 7 if quick else 16)
    out = {"F": Fs.tolist(), "hops": {}}
    for hops in (1, 2, 3, 4):
        exact = [analytics.image_fidelity(psi, analytics.analytic_channel(NoiseModel(F), hops)) for F in Fs]
        bound = [analytics.fidelity_lower_bound(8, analytics.analytic_channel(NoiseModel(F), hops)) for F in Fs]
        out["hops"][hops] = {"exact": exact, "lower_bound": bound}
    # trajectory check at a few points
    checks = []
    for hops, F in [(1, 0.97), (2, 0.95), (3, 0.98)]:
        fids = []
        for s in range(100 if quick else 3000):
            net, reg = run_image_teleportation(psi, hops, NoiseModel(F), seed=s)
            fids.append(abs(np.vdot(psi, net.state.vector(reg))) ** 2)
        ex = analytics.image_fidelity(psi, analytics.analytic_channel(NoiseModel(F), hops))
        checks.append({"hops": hops, "F": F, "exact": ex, "monte_carlo": float(np.mean(fids)),
                       "mc_stderr": float(np.std(fids) / np.sqrt(len(fids)))})
    out["trajectory_checks"] = checks
    (RES / "e2_fidelity.json").write_text(json.dumps(out, indent=1))

    fig, ax = plt.subplots(figsize=(5.2, 3.6))
    for i, hops in enumerate((1, 2, 3, 4)):
        ax.plot(Fs, out["hops"][hops]["exact"], color=COLORS[i], marker=MARKERS[i], markevery=3,
                label=f"{hops} hop{'s' if hops > 1 else ''}")
        ax.plot(Fs, out["hops"][hops]["lower_bound"], color=COLORS[i], lw=1, ls=":")
    for c in checks:
        ax.errorbar(c["F"], c["monte_carlo"], yerr=2 * c["mc_stderr"], color="#191919", fmt="x", ms=7)
    ax.set_xlabel("Elementary link fidelity F")
    ax.set_ylabel("Image-state fidelity (16x16, 8 qubits)")
    ax.set_title("Exact fidelity (solid), $p_I^n$ bound (dotted), simulation (x)", fontsize=9)
    ax.legend()
    fig.tight_layout()
    fig.savefig(FIG / "e2_fidelity_vs_link.png")
    plt.close(fig)
    return out


# --------------------------------------------------------------------- E3 --
def e3_encodings(quick: bool) -> list[dict]:
    """Read-out quality vs teleported copies for QPIE / FRQI / NEQR (ideal network)."""
    side = 16
    shot_grid = [2**k for k in range(8, 15 if quick else 19)]
    seeds = 2 if quick else 5
    rows = []
    for name, img in images(side).items():
        for enc_fn in (encode_qpie, encode_frqi, encode_neqr):
            enc = enc_fn(img)
            for shots in shot_grid:
                ps, ss = [], []
                for s in range(seeds):
                    r = teleport_and_measure(enc, shots, hops=1, mode="fast", seed=s)
                    ps.append(psnr(img, r.image))
                    ss.append(ssim(img, r.image))
                finite = [p for p in ps if np.isfinite(p)]
                rows.append({"image": name, "encoding": enc.name, "qubits": enc.num_qubits,
                             "shots": shots, "ebits_per_hop": shots * enc.num_qubits,
                             "psnr": float(np.mean(ps)),
                             "psnr_sd": float(np.std(finite)) if len(finite) == len(ps) else 0.0,
                             "ssim": float(np.mean(ss))})
    write_csv("e3_encodings", rows)

    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6))
    for i, enc_name in enumerate(("QPIE", "FRQI", "NEQR")):
        sel = [r for r in rows if r["encoding"] == enc_name and r["image"] == "photo"]
        axes[0].plot([r["shots"] for r in sel], [r["psnr"] for r in sel], color=COLORS[i],
                     marker=MARKERS[i], label=enc_name)
        axes[1].plot([r["ebits_per_hop"] for r in sel], [r["psnr"] for r in sel], color=COLORS[i],
                     marker=MARKERS[i], label=enc_name)
    classical_bits = side * side * 8
    axes[1].axvline(classical_bits, color="#666666", lw=1, ls="--")
    axes[1].annotate("raw pixels sent\nclassically (2048 bits)", (classical_bits, 33), fontsize=8,
                     color="#666666", xytext=(4, 0), textcoords="offset points")
    for ax, xl in zip(axes, ("Teleported copies (shots)", "EPR pairs consumed per hop")):
        ax.set_xscale("log", base=2)
        ax.set_xlabel(xl)
        ax.set_ylabel("PSNR (dB), 16x16 photo")
    axes[0].legend()
    axes[0].set_title("NEQR line ends where read-out becomes exact (PSNR = inf)", fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "e3_psnr_vs_shots.png")
    plt.close(fig)
    return rows


# --------------------------------------------------------------------- E4 --
def e4_mitigation(quick: bool) -> list[dict]:
    side = 16
    img = images(side)["photo"]
    shot_grid = [2**k for k in range(10, 15 if quick else 19)]
    seeds = 2 if quick else 5
    rows = []
    for hops, F in [(1, 0.97), (2, 0.97), (4, 0.97), (2, 0.92)]:
        noise = NoiseModel(link_fidelity=F)
        for enc_fn in (encode_qpie, encode_neqr):
            enc = enc_fn(img)
            for shots in shot_grid:
                raw, mit = [], []
                for s in range(seeds):
                    r = teleport_and_measure(enc, shots, hops, noise, mode="fast", seed=s, mitigate=True)
                    raw.append(psnr(img, r.image))
                    mit.append(psnr(img, r.image_mitigated))
                rows.append({"hops": hops, "F": F, "encoding": enc.name, "shots": shots,
                             "flip_q": round(r.flip_q, 4), "psnr_raw": float(np.mean(raw)),
                             "psnr_mitigated": float(np.mean(mit))})
    write_csv("e4_mitigation", rows)

    fig, axes = plt.subplots(1, 2, figsize=(9, 3.6), sharey=True)
    for ax, enc_name in zip(axes, ("QPIE", "NEQR")):
        for i, (hops, F) in enumerate([(1, 0.97), (2, 0.97), (4, 0.97)]):
            sel = [r for r in rows if r["encoding"] == enc_name and r["hops"] == hops and r["F"] == F]
            x = [r["shots"] for r in sel]
            ax.plot(x, [r["psnr_mitigated"] for r in sel], color=COLORS[i], marker=MARKERS[i],
                    label=f"{hops} hop(s), mitigated")
            ax.plot(x, [r["psnr_raw"] for r in sel], color=COLORS[i], lw=1, ls="--")
        ax.set_xscale("log", base=2)
        ax.set_xlabel("Teleported copies (shots)")
        ax.set_title(f"{enc_name}, F = 0.97 (dashed = raw)", fontsize=9)
    axes[0].set_ylabel("PSNR (dB), 16x16 photo")
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(FIG / "e4_mitigation.png")
    plt.close(fig)
    return rows


# --------------------------------------------------------------------- E5 --
def e5_security(quick: bool) -> dict:
    rng = np.random.default_rng(0)
    results = []
    for side in (8, 16):
        for name, img in images(side).items():
            mags, mask = security.legacy_scrambled_magnitudes(img, rng)
            rec, _ = security.legacy_attack(mags, side)
            orient = [img, img[::-1], img[:, ::-1], img[::-1, ::-1]]
            exact = any(np.allclose(rec, o, atol=1e-6) for o in orient)
            results.append({"side": side, "image": name, "recovered_up_to_flip": bool(exact),
                            "psnr_best_orientation": max(psnr(o, rec) for o in orient)})
    stats = security.classical_channel_statistics(
        [im for im in images(8).values()], runs_per_image=60 if quick else 1200, hops=2)
    out = {"legacy_attack": results, "classical_channel": stats}
    (RES / "e5_security.json").write_text(json.dumps(out, indent=1))
    return out


# --------------------------------------------------------------------- E6 --
def e6_qhed(quick: bool) -> list[dict]:
    img = images(16)["photo"]
    rows = []
    shot_grid = [2**k for k in range(10, 14 if quick else 17)]
    for F, hops in [(1.0, 2), (0.97, 2)]:
        for shots in shot_grid:
            r = distributed_edge_detection(img, shots, hops, NoiseModel(F), mode="fast", seed=1)
            corr = np.mean([np.corrcoef(r[d].ravel(), r[d + "_exact"].ravel())[0, 1]
                            for d in ("horizontal", "vertical")])
            rows.append({"F": F, "hops": hops, "shots": shots, "edge_map_correlation": float(corr),
                         "p_edge_h": r["horizontal_p_edge"], "p_edge_v": r["vertical_p_edge"]})
    # faithful spot check
    r = distributed_edge_detection(img, 2000 if quick else 8000, 2, NoiseModel(), mode="faithful", seed=2)
    corr = np.mean([np.corrcoef(r[d].ravel(), r[d + "_exact"].ravel())[0, 1] for d in ("horizontal", "vertical")])
    rows.append({"F": 1.0, "hops": 2, "shots": r["shots"], "edge_map_correlation": float(corr),
                 "p_edge_h": r["horizontal_p_edge"], "p_edge_v": r["vertical_p_edge"], "mode": "faithful"})
    for row in rows:
        row.setdefault("mode", "fast")
    write_csv("e6_qhed", rows)

    fig, axes = plt.subplots(1, 4, figsize=(10, 2.8))
    big = distributed_edge_detection(img, 2**16, 2, NoiseModel(), mode="fast", seed=3)
    panels = [(img, "Alice's image (never measured)"),
              (big["horizontal_exact"] + big["vertical_exact"], "Classical |grad|"),
              (big["horizontal"] + big["vertical"], "Bob: QHED, 65,536 copies"),
              (distributed_edge_detection(img, 2**12, 2, NoiseModel(), mode="fast", seed=4)["horizontal"] +
               distributed_edge_detection(img, 2**12, 2, NoiseModel(), mode="fast", seed=5)["vertical"],
               "Bob: QHED, 4,096 copies")]
    for ax, (im, t) in zip(axes, panels):
        ax.imshow(im, cmap="gray", interpolation="nearest")
        ax.set_title(t, fontsize=8)
        ax.axis("off")
    fig.tight_layout()
    fig.savefig(FIG / "e6_qhed_edges.png")
    plt.close(fig)
    return rows


# --------------------------------------------------------------------- E7 --
def e7_qiskit(quick: bool) -> list[dict]:
    from qimtel.qiskit_circuits import build_teleportation_circuit, run_on_aer

    rows = []
    for side, hops in [(2, 1), (2, 2), (4, 1)] + ([] if quick else [(4, 2)]):
        img = images(side)["checker"] if side > 2 else np.array([[30.0, 200.0], [120.0, 255.0]])
        a = encode_qpie(img).amplitudes.real
        for dep in (0.0, 0.01):
            t = time.time()
            d = run_on_aer(a, hops, shots=8192 if quick else 32768, depol_2q=dep)
            qc = build_teleportation_circuit(a, hops)
            rows.append({"side": side, "hops": hops, "depol_2q": dep, "qubits": qc.num_qubits,
                         "cx_gates": int(qc.count_ops().get("cx", 0)),
                         "tv_to_ideal": float(0.5 * np.abs(d - a**2).sum()),
                         "seconds": round(time.time() - t, 2)})
    write_csv("e7_qiskit", rows)
    return rows


# --------------------------------------------------------------------- E8 --
def e8_scaling(quick: bool) -> list[dict]:
    rows = []
    for side in (4, 8, 16, 32, 64) if not quick else (4, 8, 16):
        n = 2 * int(np.log2(side))
        psi = encode_qpie(images(side)["photo"]).amplitudes
        for hops in (1, 3):
            t = time.time()
            reps = 5
            for s in range(reps):
                net, reg = run_image_teleportation(psi, hops, seed=s)
            dt = (time.time() - t) / reps
            rows.append({"side": side, "n": n, "hops": hops,
                         "legacy_width_3n": 3 * n,
                         "legacy_statevector_MiB": 16 * 2 ** (3 * n) / 2**20,
                         "recycled_width": net.resources.peak_live_qubits,
                         "recycled_statevector_MiB": 16 * 2 ** net.resources.peak_live_qubits / 2**20,
                         "seconds_per_copy": round(dt, 4)})
    write_csv("e8_scaling", rows)
    return rows


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true")
    ap.add_argument("--only", nargs="*")
    a = ap.parse_args()
    RES.mkdir(parents=True, exist_ok=True)
    FIG.mkdir(parents=True, exist_ok=True)
    exps = {"e1": e1_equivalence, "e2": e2_fidelity, "e3": e3_encodings, "e4": e4_mitigation,
            "e5": e5_security, "e6": e6_qhed, "e7": e7_qiskit, "e8": e8_scaling}
    for k, fn in exps.items():
        if a.only and k not in a.only:
            continue
        t = time.time()
        fn(a.quick)
        print(f"{k} done in {time.time() - t:.1f}s", flush=True)


if __name__ == "__main__":
    main()
