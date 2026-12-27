"""End-to-end teleport-and-read-out pipelines and image-quality metrics.

Two pipelines produce Bob's measurement record:

* ``faithful``: every shot is a fresh physical copy that Alice prepares and
  teleports through the network simulator; Bob measures the qubits he holds.
  Nothing but classical bits crosses between nodes.
* ``fast``: uses the proved product-channel model (see analytics.py) to draw
  the same outcome distribution directly. It is validated against the faithful
  pipeline in tests/test_equivalence.py and is what makes large-shot
  experiments cheap.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import analytics
from .encodings import Encoded, decode
from .network import run_image_teleportation
from .noise import IDEAL, NoiseModel


@dataclass
class ReadoutResult:
    counts: np.ndarray
    shots: int
    image: np.ndarray
    image_mitigated: np.ndarray | None
    flip_q: float
    resources: dict = field(default_factory=dict)
    classical_bits_seen: list = field(default_factory=list)


def per_qubit_flip(noise: NoiseModel, hops: int, trials: int = 4000) -> float:
    if noise.is_ideal:
        return 0.0
    if noise.gate_error == 0 and noise.meas_error == 0:
        ch = analytics.analytic_channel(NoiseModel(noise.link_fidelity), hops)
    else:
        ch = analytics.estimate_channel(noise, hops, trials=trials)
    return analytics.flip_probability(ch)


def teleport_and_measure(
    enc: Encoded,
    shots: int,
    hops: int = 1,
    noise: NoiseModel = IDEAL,
    mode: str = "fast",
    seed: int | None = None,
    mitigate: bool = False,
    flip_q: float | None = None,
) -> ReadoutResult:
    rng = np.random.default_rng(seed)
    dim = enc.amplitudes.size
    n = enc.num_qubits
    if flip_q is None:
        flip_q = per_qubit_flip(noise, hops)
    resources = {
        "ebits": shots * n * hops,
        "classical_bits": shots * 2 * n * hops,
        "copies_prepared": shots,
    }
    eve: list = []
    if mode == "fast":
        if noise.memory_error:
            raise ValueError("fast mode does not model memory dephasing; use mode='faithful'")
        p = np.abs(enc.amplitudes) ** 2
        p = analytics.apply_bitflip(p, flip_q) if flip_q > 0 else p
        p = p / p.sum()
        counts = rng.multinomial(shots, p).astype(float)
    elif mode == "faithful":
        counts = np.zeros(dim)
        peak = 0
        for _ in range(shots):
            net, bob_reg = run_image_teleportation(
                enc.amplitudes, hops=hops, noise=noise, seed=int(rng.integers(2**63))
            )
            outcome = 0
            for q in bob_reg:  # Bob measures his qubits (MSB first)
                outcome = (outcome << 1) | net.measure("Bob", q)
            counts[outcome] += 1
            peak = max(peak, net.resources.peak_live_qubits)
            if len(eve) < 64:
                eve.append([m.bits for m in net.classical_log])
        resources["peak_live_qubits"] = peak
    else:
        raise ValueError("mode must be 'fast' or 'faithful'")
    est = counts / shots
    image = decode(enc, est)
    image_mit = None
    if mitigate and flip_q > 0:
        image_mit = decode(enc, analytics.invert_bitflip(est, flip_q))
    return ReadoutResult(counts, shots, image, image_mit, flip_q, resources, eve)


# ------------------------------------------------------------------ metrics --

def mse(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.mean((np.asarray(a, float) - np.asarray(b, float)) ** 2))


def psnr(ref: np.ndarray, test: np.ndarray, peak: float = 255.0) -> float:
    m = mse(ref, test)
    return float("inf") if m == 0 else float(10 * np.log10(peak**2 / m))


def ssim(ref: np.ndarray, test: np.ndarray) -> float:
    from skimage.metrics import structural_similarity

    ref = np.asarray(ref, float)
    win = min(7, ref.shape[0] - (1 - ref.shape[0] % 2))
    if win < 3:
        return float("nan")
    return float(structural_similarity(ref, np.asarray(test, float), data_range=255.0, win_size=win))
