"""Closed-form channel model for image teleportation over a repeater chain.

Key observation (proved in docs/paper.md, checked numerically in tests):
the protocol is a Clifford circuit and every noise source is a Pauli channel,
so teleporting an n-qubit register qubit-by-qubit over an h-hop chain acts on
the image state as a *product* of n identical single-qubit Pauli channels

        E = Lambda^{(x) n},  Lambda(rho) = sum_P p_P P rho P.

Consequences used in this project:
1. With link noise only (Werner pairs of fidelity F), Lambda is depolarising
   with parameter w_eff = w^h, w = (4F-1)/3 (Werner parameters multiply under
   ideal swapping).
2. A computational-basis read-out sees only X/Y errors, so the measured
   distribution is the ideal one passed through n binary symmetric channels
   with flip probability q = p_X + p_Y.
3. For q < 1/2 that map is invertible: dividing the Walsh-Hadamard spectrum by
   (1-2q)^{|s|} undoes it exactly ("channel-inversion mitigation").
"""
from __future__ import annotations

import numpy as np

from .noise import NoiseModel
from .network import QuantumNetwork, teleport_qubit

PAULI_MATS = {
    "I": np.eye(2, dtype=complex),
    "X": np.array([[0, 1], [1, 0]], dtype=complex),
    "Y": np.array([[0, -1j], [1j, 0]], dtype=complex),
    "Z": np.array([[1, 0], [0, -1]], dtype=complex),
}


def werner_param(fidelity: float) -> float:
    return (4.0 * fidelity - 1.0) / 3.0


def chain_werner(fidelity: float, hops: int) -> float:
    return werner_param(fidelity) ** hops


def depolarising_probs(w: float) -> dict[str, float]:
    return {"I": (1 + 3 * w) / 4, "X": (1 - w) / 4, "Y": (1 - w) / 4, "Z": (1 - w) / 4}


def analytic_channel(noise: NoiseModel, hops: int) -> dict[str, float]:
    """Exact per-qubit channel when only link noise is present."""
    if noise.gate_error or noise.meas_error or noise.memory_error:
        raise ValueError("closed form covers link noise only; use estimate_channel")
    return depolarising_probs(chain_werner(noise.link_fidelity, hops))


def estimate_channel(noise: NoiseModel, hops: int, trials: int = 4000, seed: int = 0) -> dict[str, float]:
    """Monte-Carlo process estimate of the per-qubit Pauli channel of the full protocol.

    Teleports one half of a Bell pair (the other half is a reference kept by
    Alice and never touched) and identifies which Pauli Bob's qubit carries.
    Memory dephasing is register-size dependent and is not included here.
    """
    rng = np.random.default_rng(seed)
    counts = dict.fromkeys("IXYZ", 0)
    bell = np.array([1, 0, 0, 1], dtype=complex) / np.sqrt(2)
    refs = {p: np.kron(PAULI_MATS["I"], PAULI_MATS[p]) @ bell for p in "IXYZ"}
    path = ["Alice"] + [f"R{i}" for i in range(1, hops)] + ["Bob"]
    nm = NoiseModel(noise.link_fidelity, noise.gate_error, noise.meas_error, 0.0)
    for _ in range(trials):
        net = QuantumNetwork(path=path, noise=nm, seed=int(rng.integers(2**63)))
        ref, q = net.prepare("Alice", bell, tag="ref")
        out = teleport_qubit(net, q)
        vec = net.state.vector([ref, out])
        overlaps = {p: abs(np.vdot(r, vec)) ** 2 for p, r in refs.items()}
        counts[max(overlaps, key=overlaps.get)] += 1
    return {p: c / trials for p, c in counts.items()}


def flip_probability(channel: dict[str, float]) -> float:
    return channel["X"] + channel["Y"]


# ---------------------------------------------------------- distributions --

def apply_bitflip(prob: np.ndarray, q: float | np.ndarray) -> np.ndarray:
    """Pass a distribution over n-bit strings through n independent BSC(q)."""
    prob = np.asarray(prob, dtype=float)
    n = int(np.log2(prob.size))
    qs = np.broadcast_to(np.asarray(q, dtype=float), (n,))
    t = prob.reshape((2,) * n)
    for ax in range(n):
        m = np.array([[1 - qs[ax], qs[ax]], [qs[ax], 1 - qs[ax]]])
        t = np.moveaxis(np.tensordot(m, t, axes=([1], [ax])), 0, ax)
    return t.reshape(-1)


def invert_bitflip(prob: np.ndarray, q: float | np.ndarray) -> np.ndarray:
    """Exact inverse of ``apply_bitflip`` (requires q < 1/2), then project to the simplex."""
    prob = np.asarray(prob, dtype=float)
    n = int(np.log2(prob.size))
    qs = np.broadcast_to(np.asarray(q, dtype=float), (n,))
    if np.any(qs >= 0.5):
        raise ValueError("bit-flip channel with q >= 1/2 is not invertible")
    t = prob.reshape((2,) * n)
    for ax in range(n):
        m = np.array([[1 - qs[ax], -qs[ax]], [-qs[ax], 1 - qs[ax]]]) / (1 - 2 * qs[ax])
        t = np.moveaxis(np.tensordot(m, t, axes=([1], [ax])), 0, ax)
    return project_simplex(t.reshape(-1))


def inversion_noise_ratio(n: int, q: float, shots: int) -> float:
    """Predicted noise-to-signal ratio of the exact inverse.

    Inverting n bit-flip channels multiplies statistical noise by A = (1 - 2q)^-n. A bin of a
    2^n-outcome histogram has signal ~2^-n and shot noise ~sqrt(2^-n / shots), so the inverse's
    per-bin noise-to-signal ratio is about A * sqrt(2^n / shots). Uses only n, q and shots.
    """
    return float((1 - 2 * q) ** (-n) * np.sqrt(2**n / shots))


def ibu_bitflip(counts: np.ndarray, q: float, max_iter: int = 300) -> tuple[np.ndarray, int]:
    """Iterative Bayesian unfolding (Richardson-Lucy) of n bit-flip channels, stopped by the
    discrepancy principle: stop once the model explains the counts to within chi^2 <= 2^n.
    Always stays on the simplex and never amplifies noise without bound."""
    c = np.asarray(counts, dtype=float)
    N = c.sum()
    t = c / N
    p = np.full_like(t, 1.0 / t.size)
    it = 0
    for it in range(max_iter):
        mp = apply_bitflip(p, q)
        if np.sum((c - N * mp) ** 2 / np.maximum(N * mp, 1e-12)) <= t.size:
            break
        p = p * apply_bitflip(np.divide(t, mp, out=np.zeros_like(t), where=mp > 0), q)
        p /= p.sum()
    return p, it


def mitigate_bitflip(counts: np.ndarray, q: float) -> tuple[np.ndarray, str]:
    """Noise-adaptive mitigation: exact inverse when its predicted noise is small
    (ratio <= 0.5), otherwise discrepancy-stopped IBU. Returns (probabilities, method)."""
    c = np.asarray(counts, dtype=float)
    n = int(np.log2(c.size))
    if inversion_noise_ratio(n, q, int(c.sum())) <= 0.5:
        return invert_bitflip(c / c.sum(), q), "exact inverse"
    p, it = ibu_bitflip(c, q)
    return p, f"IBU ({it} iterations)"


def project_simplex(v: np.ndarray) -> np.ndarray:
    """Euclidean projection onto the probability simplex (Duchi et al. 2008)."""
    u = np.sort(v)[::-1]
    css = np.cumsum(u)
    rho = np.nonzero(u * np.arange(1, v.size + 1) > (css - 1))[0][-1]
    theta = (css[rho] - 1) / (rho + 1.0)
    return np.maximum(v - theta, 0)


# --------------------------------------------------------------- fidelity --

def image_fidelity(amplitudes: np.ndarray, channel: dict[str, float]) -> float:
    """Exact <psi| Lambda^{(x)n}(|psi><psi|) |psi> via the density matrix."""
    psi = np.asarray(amplitudes, dtype=complex)
    n = int(np.log2(psi.size))
    rho = np.outer(psi, psi.conj()).reshape((2,) * (2 * n))
    for ax in range(n):
        new = np.zeros_like(rho)
        for p, prob in channel.items():
            if prob == 0:
                continue
            m = PAULI_MATS[p]
            r = np.moveaxis(np.tensordot(m, rho, axes=([1], [ax])), 0, ax)
            r = np.moveaxis(np.tensordot(m.conj(), r, axes=([1], [n + ax])), 0, n + ax)
            new += prob * r
        rho = new
    rho = rho.reshape(2**n, 2**n)
    return float(np.real(np.vdot(psi, rho @ psi)))


def fidelity_lower_bound(n: int, channel: dict[str, float]) -> float:
    """F >= p_I^n (the no-error term); tight for generic states."""
    return channel["I"] ** n
