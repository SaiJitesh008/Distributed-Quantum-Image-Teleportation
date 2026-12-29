"""Security analysis: what an eavesdropper learns.

1. ``legacy_attack`` breaks the original "blind receiver" demo. That version
   sent Bob's *uncorrected state vector* over a classical WebSocket. An X/Z
   Pauli frame only XOR-permutes basis indices and flips signs, so the
   magnitudes |a_j| are the image pixels with their indices XORed by an
   unknown n-bit mask. Trying all 2^n masks and keeping the smoothest image
   recovers the picture without the key (up to a mirror flip,
   because XOR with all-ones on the row/column bits is a reflection).
2. ``classical_channel_statistics`` checks the property that *does* hold in a
   correct implementation: the teleportation bits are uniformly random and
   independent of the image (they form a quantum one-time pad).
"""
from __future__ import annotations

import numpy as np
from scipy import stats

from .encodings import encode_qpie
from .network import run_image_teleportation


def legacy_scrambled_magnitudes(img: np.ndarray, rng: np.random.Generator) -> tuple[np.ndarray, int]:
    """What the legacy receiver got before correction: |a_{j xor m}| * norm."""
    enc = encode_qpie(img)
    n = enc.num_qubits
    mask = int(rng.integers(2**n))
    idx = np.arange(2**n) ^ mask
    return np.abs(enc.amplitudes[idx]) * enc.side_info["norm"], mask


def total_variation(img: np.ndarray) -> float:
    return float(np.abs(np.diff(img, axis=0)).sum() + np.abs(np.diff(img, axis=1)).sum())


def legacy_attack(magnitudes: np.ndarray, side: int) -> tuple[np.ndarray, int]:
    """Key-less recovery: choose the XOR mask whose image has minimal total variation."""
    dim = magnitudes.size
    best, best_mask = None, 0
    for m in range(dim):
        cand = magnitudes[np.arange(dim) ^ m].reshape(side, side)
        tv = total_variation(cand)
        if best is None or tv < best:
            best, best_mask = tv, m
    return magnitudes[np.arange(dim) ^ best_mask].reshape(side, side), best_mask


def classical_channel_statistics(images: list[np.ndarray], runs_per_image: int = 200, hops: int = 2,
                                 seed: int = 0) -> dict:
    """Chi-square uniformity test of all classical bits, and a test of image-independence."""
    rng = np.random.default_rng(seed)
    per_image_ones = []
    all_bits = []
    for img in images:
        enc = encode_qpie(img)
        ones = total = 0
        for _ in range(runs_per_image):
            net, _ = run_image_teleportation(enc.amplitudes, hops=hops, seed=int(rng.integers(2**63)))
            bits = [b for m in net.classical_log for b in m.bits]
            all_bits.extend(bits)
            ones += sum(bits)
            total += len(bits)
        per_image_ones.append((ones, total - ones))
    all_bits = np.array(all_bits)
    k1 = int(all_bits.sum())
    k0 = all_bits.size - k1
    uniform_p = stats.chisquare([k0, k1]).pvalue
    indep_p = stats.chi2_contingency(np.array(per_image_ones)).pvalue
    return {
        "bits": int(all_bits.size),
        "fraction_ones": k1 / all_bits.size,
        "uniformity_p_value": float(uniform_p),
        "image_independence_p_value": float(indep_p),
    }
