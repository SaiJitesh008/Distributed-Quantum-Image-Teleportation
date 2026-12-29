"""Distributed quantum image processing: edge detection *at the receiver*.

Reading a QPIE image out completely needs O(N^2 / eps^2) teleported copies, so
teleporting it only to measure it is never cheaper than sending pixels. The
case where teleportation makes sense is when the receiver keeps processing the
image as a quantum state. As a concrete workload Bob runs a quantum Hadamard
edge detector (QHED; Yao et al., PRX 2017) on the state he received:

    ancilla a in |+>,  controlled cyclic shift by s on the register,  H on a.

Post-selecting a = 1 leaves amplitudes (c_j - c_{j-s}) / 2, i.e. the horizontal
(s = 1) or vertical (s = N) gradient of the image. Bob never learns the image
itself, only where its edges are.
"""
from __future__ import annotations

import numpy as np

from . import analytics
from .encodings import encode_qpie
from .network import run_image_teleportation
from .noise import IDEAL, NoiseModel
from .statevector import LabelledState


def _shift_perm(n: int, shift: int) -> np.ndarray:
    """Permutation on (ancilla, register): identity if ancilla=0, +shift if 1."""
    dim = 2**n
    idx = np.arange(dim)
    return np.concatenate([idx, dim + (idx + shift) % dim])


def qhed_shot_on_network(net, bob_reg: list[str], shift: int) -> tuple[int, int]:
    anc = net.new_ancilla("Bob")
    net.gate("Bob", "H", anc)
    net.permute("Bob", [anc] + bob_reg, _shift_perm(len(bob_reg), shift))
    net.gate("Bob", "H", anc)
    a = net.measure("Bob", anc)
    pos = 0
    for q in bob_reg:
        pos = (pos << 1) | net.measure("Bob", q)
    return a, pos


def classical_gradient(img: np.ndarray, shift: int) -> np.ndarray:
    flat = np.asarray(img, float).reshape(-1)
    return np.abs(flat - np.roll(flat, shift)).reshape(img.shape)


def distributed_edge_detection(
    img: np.ndarray,
    shots: int,
    hops: int = 1,
    noise: NoiseModel = IDEAL,
    mode: str = "faithful",
    seed: int | None = None,
) -> dict:
    """Teleport the QPIE image to Bob, who runs QHED; half the shots per direction."""
    rng = np.random.default_rng(seed)
    enc = encode_qpie(img)
    n, side = enc.num_qubits, enc.side
    hits = {1: np.zeros(2**n), side: np.zeros(2**n)}
    used = {1: 0, side: 0}
    channel = None
    if mode == "fast":
        channel = (analytics.analytic_channel(noise, hops) if not noise.is_ideal
                   else {"I": 1.0, "X": 0.0, "Y": 0.0, "Z": 0.0})
    for k in range(shots):
        shift = 1 if k % 2 == 0 else side
        used[shift] += 1
        if mode == "faithful":
            net, bob_reg = run_image_teleportation(enc.amplitudes, hops, noise,
                                                    seed=int(rng.integers(2**63)))
            a, pos = qhed_shot_on_network(net, bob_reg, shift)
        else:  # Pauli-trajectory shortcut: same distribution, no network bookkeeping
            st = LabelledState(rng)
            labels = [f"b{i}" for i in range(n)]
            st.add_qubits(labels, enc.amplitudes)
            paulis = rng.choice(4, size=n, p=[channel[p] for p in "IXYZ"])
            for lab, pi in zip(labels, paulis):
                st.pauli("IXYZ"[pi], lab)
            st.add_qubits(["anc"])
            st.apply_1q("H", "anc")
            st.permute(["anc"] + labels, _shift_perm(n, shift))
            st.apply_1q("H", "anc")
            a = st.measure("anc")
            pos = 0
            for lab in labels:
                pos = (pos << 1) | st.measure(lab)
        if a == 1:
            hits[shift][pos] += 1
    out = {}
    for shift, name in ((1, "horizontal"), (side, "vertical")):
        p1 = hits[shift].sum() / max(used[shift], 1)
        # |c_j - c_{j-s}| = 2 sqrt(P(a=1, j)) ; rescale with the classical norm
        est = 2 * np.sqrt(hits[shift] / max(used[shift], 1)) * enc.side_info["norm"]
        out[name] = est.reshape(side, side)
        out[name + "_exact"] = classical_gradient(img, shift)
        out[name + "_p_edge"] = p1
    out["shots"] = shots
    return out
