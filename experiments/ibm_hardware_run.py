"""Teleport gallery images on real IBM Quantum hardware (dynamic circuits) and compare with simulation.

Each image is QPIE-encoded on Alice's qubits and teleported qubit by qubit to Bob's qubits over a
1- or 2-hop chain with mid-circuit Bell measurements and classical feed-forward (``if_test``).
Bob's qubits are then measured; the histogram over many shots is his image.

Usage (PowerShell or bash):

    # 1. rehearsal on this laptop: a noisy simulator that mimics an IBM device, no account needed
    python experiments/ibm_hardware_run.py --fake

    # 2. real hardware (token from https://quantum.cloud.ibm.com, saved once)
    python experiments/ibm_hardware_run.py --save-token YOUR_API_KEY
    python experiments/ibm_hardware_run.py                    # least-busy device, 2x2 and 4x4 images
    python experiments/ibm_hardware_run.py --backend ibm_torino --hops 1 2 --shots 4096

Results go to experiments/results/ibm/ (JSON + CSV) and experiments/figures/ibm_<tag>.png.
The token is never written to the repository: save_account stores it in your user profile
(~/.qiskit/qiskit-ibm.json).
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import pathlib
import sys

import numpy as np
from PIL import Image

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from qimtel.analytics import apply_bitflip  # noqa: E402
from qimtel.qiskit_circuits import build_teleportation_circuit, run_on_aer  # noqa: E402

DEFAULT_IMAGES = ["2/checkerboard", "2/page", "2/brick", "2/grass",
                  "4/retina", "4/clock", "4/text", "4/hubble"]


def load(gid: str) -> tuple[np.ndarray, np.ndarray]:
    img = np.asarray(Image.open(ROOT / "gallery" / f"{gid}.png").convert("L"), float)
    amps = img.ravel() / np.linalg.norm(img)
    return img, amps


def counts_to_dist(counts: dict, n: int) -> np.ndarray:
    """Same index convention as qimtel.qiskit_circuits.run_on_aer."""
    dist = np.zeros(2**n)
    for key, c in counts.items():
        dist[int(key.replace(" ", ""), 2)] += c
    return dist / dist.sum()


def rebuild(dist: np.ndarray, img: np.ndarray) -> np.ndarray:
    v = np.sqrt(dist)
    return np.clip(v / max(np.linalg.norm(v), 1e-12) * np.linalg.norm(img), 0, 255).reshape(img.shape)


def psnr(a, b):
    m = np.mean((np.asarray(a, float) - np.asarray(b, float)) ** 2)
    return float("inf") if m == 0 else float(10 * np.log10(255**2 / m))


def fit_flip_q(p_ideal: np.ndarray, p_obs: np.ndarray) -> float:
    """Effective per-qubit bit-flip probability that best explains the hardware histogram."""
    qs = np.linspace(0, 0.5, 501)
    tv = [0.5 * np.abs(apply_bitflip(p_ideal, q) - p_obs).sum() for q in qs]
    return float(qs[int(np.argmin(tv))])


def get_backend(args):
    if args.fake:
        from qiskit_aer import AerSimulator
        from qiskit_ibm_runtime.fake_provider import FakeTorino
        return AerSimulator.from_backend(FakeTorino()), "fake_torino (noisy simulator, not hardware)"
    from qiskit_ibm_runtime import QiskitRuntimeService
    service = QiskitRuntimeService(instance=args.instance) if args.instance else QiskitRuntimeService()
    if args.backend:
        b = service.backend(args.backend)
    else:
        b = service.least_busy(operational=True, simulator=False, dynamic_circuits=True)
    return b, b.name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", nargs="+", default=DEFAULT_IMAGES, help="gallery ids, e.g. 2/grass 4/clock")
    ap.add_argument("--hops", nargs="+", type=int, default=[1], help="1 = Alice-Bob, 2 = one repeater")
    ap.add_argument("--shots", type=int, default=4096)
    ap.add_argument("--backend", help="device name; default: least busy with dynamic circuits")
    ap.add_argument("--instance", help="IBM Cloud instance CRN or name (optional)")
    ap.add_argument("--fake", action="store_true", help="rehearse on a simulated IBM device, no account")
    ap.add_argument("--save-token", metavar="API_KEY", help="save your IBM Quantum API key once, then exit")
    ap.add_argument("--job-id", help="re-download the results of an earlier job instead of submitting")
    args = ap.parse_args()

    if args.save_token:
        from qiskit_ibm_runtime import QiskitRuntimeService
        QiskitRuntimeService.save_account(channel="ibm_quantum_platform", token=args.save_token,
                                          instance=args.instance, overwrite=True, set_as_default=True)
        print("Saved. Now run: python experiments/ibm_hardware_run.py")
        return

    from qiskit.transpiler import generate_preset_pass_manager
    from qiskit_ibm_runtime import SamplerV2

    backend, backend_name = get_backend(args)
    print(f"backend: {backend_name}")
    pm = generate_preset_pass_manager(backend=backend, optimization_level=1)

    jobs_meta, pubs = [], []
    for h in args.hops:
        for gid in args.images:
            img, amps = load(gid)
            qc = build_teleportation_circuit(amps, hops=h)
            isa = pm.run(qc)
            pubs.append(isa)
            jobs_meta.append({"image": gid, "side": img.shape[0], "qubits_image": int(np.log2(amps.size)),
                              "hops": h, "circuit_qubits": qc.num_qubits, "depth": isa.depth(),
                              "two_qubit_gates": sum(v for k, v in isa.count_ops().items() if k in ("cz", "ecr", "cx"))})
            print(f"  {gid:16s} hops={h}  width={qc.num_qubits:2d}  transpiled depth={isa.depth()}")

    if args.job_id:
        from qiskit_ibm_runtime import QiskitRuntimeService
        job = QiskitRuntimeService().job(args.job_id)
    else:
        sampler = SamplerV2(mode=backend)
        job = sampler.run(pubs, shots=args.shots)
        print(f"job id: {job.job_id()}  (keep it: --job-id re-downloads the results later)")
        print("waiting in the queue... (this can take minutes to hours on the free plan)")
    result = job.result()

    tag = ("fake_" if args.fake else "") + dt.datetime.now().strftime("%Y%m%d_%H%M")
    out_dir = ROOT / "experiments" / "results" / "ibm"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows, figs = [], []
    for meta, pub_result in zip(jobs_meta, result):
        img, amps = load(meta["image"])
        n = meta["qubits_image"]
        p_ideal = np.abs(amps) ** 2
        p_hw = counts_to_dist(pub_result.data.image.get_counts(), n)
        p_aer = run_on_aer(amps, hops=meta["hops"], shots=args.shots)
        row = {**meta, "backend": backend_name, "shots": args.shots,
               "tv_hardware": round(0.5 * float(np.abs(p_hw - p_ideal).sum()), 4),
               "tv_ideal_sim": round(0.5 * float(np.abs(p_aer - p_ideal).sum()), 4),
               "fidelity_hardware": round(float(np.sum(np.sqrt(p_hw * p_ideal))) ** 2, 4),
               "psnr_hardware": round(psnr(img, rebuild(p_hw, img)), 2),
               "psnr_ideal_sim": round(psnr(img, rebuild(p_aer, img)), 2),
               "effective_flip_q": round(fit_flip_q(p_ideal, p_hw), 3)}
        rows.append(row)
        figs.append((img, rebuild(p_aer, img), rebuild(p_hw, img), row))
        print(f"  {meta['image']:16s} hops={meta['hops']}  PSNR sim {row['psnr_ideal_sim']:6.2f} dB | "
              f"hardware {row['psnr_hardware']:6.2f} dB | fidelity {row['fidelity_hardware']:.3f} | "
              f"q_eff {row['effective_flip_q']:.3f}")

    job_id = job.job_id() if hasattr(job, "job_id") else None
    (out_dir / f"ibm_{tag}.json").write_text(json.dumps({"backend": backend_name, "job_id": job_id,
                                                          "rows": rows}, indent=1))
    with open(out_dir / f"ibm_{tag}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, axes = plt.subplots(3, len(figs), figsize=(1.6 * len(figs), 5.2), squeeze=False)
    for j, (orig, sim, hw, row) in enumerate(figs):
        for i, (im, lab) in enumerate(((orig, "original"), (sim, "ideal sim"), (hw, "IBM" if not args.fake else "fake IBM"))):
            ax = axes[i][j]
            ax.imshow(im, cmap="gray", vmin=0, vmax=255, interpolation="nearest")
            ax.set_xticks([]); ax.set_yticks([])
            if j == 0:
                ax.set_ylabel(lab)
        axes[0][j].set_title(f"{row['image'].split('/')[1]}\nh={row['hops']}", fontsize=8)
        axes[2][j].set_xlabel(f"{row['psnr_hardware']} dB", fontsize=8)
    fig.suptitle(f"Quantum image teleportation on {backend_name}, {args.shots} shots")
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig_path = ROOT / "experiments" / "figures" / f"ibm_{tag}.png"
    fig.savefig(fig_path, dpi=150)
    print(f"saved {out_dir / f'ibm_{tag}.csv'} and {fig_path}")


if __name__ == "__main__":
    main()
