"""A small labelled-qubit state-vector simulator with qubit recycling.

The simulator stores the joint pure state of all *live* qubits as a rank-k
tensor of shape (2,)*k. Every qubit carries a string label, so higher layers
(the network model) can enforce which node owns which qubit.

The important feature for this project is ``measure(..., remove=True)``: once a
qubit has been measured it is in a product state with everything else, so its
axis can be projected out and dropped. Teleporting an n-qubit register one
qubit at a time over an h-hop repeater chain therefore never needs more than
``n + 2*(h+1)`` live qubits, instead of the ``3n`` qubits a monolithic circuit
needs. That is what lets 16x16 (8 qubits) and 32x32 (10 qubits) images be
teleported through multi-hop chains on a laptop.
"""
from __future__ import annotations

import numpy as np

SQRT1_2 = 1.0 / np.sqrt(2.0)

GATES = {
    "I": np.eye(2, dtype=complex),
    "X": np.array([[0, 1], [1, 0]], dtype=complex),
    "Y": np.array([[0, -1j], [1j, 0]], dtype=complex),
    "Z": np.array([[1, 0], [0, -1]], dtype=complex),
    "H": SQRT1_2 * np.array([[1, 1], [1, -1]], dtype=complex),
    "S": np.array([[1, 0], [0, 1j]], dtype=complex),
}


class LabelledState:
    """Pure state of a growing/shrinking set of labelled qubits."""

    def __init__(self, rng: np.random.Generator | None = None):
        self.labels: list[str] = []
        self.psi = np.ones((), dtype=complex)  # scalar = empty register
        self.rng = rng if rng is not None else np.random.default_rng()

    # ------------------------------------------------------------------ utils
    @property
    def num_qubits(self) -> int:
        return len(self.labels)

    def _axis(self, label: str) -> int:
        try:
            return self.labels.index(label)
        except ValueError as exc:  # pragma: no cover - defensive
            raise KeyError(f"qubit {label!r} does not exist") from exc

    def add_qubits(self, labels: list[str], amplitudes: np.ndarray | None = None) -> None:
        """Append fresh qubits in |0..0> (or in the given state).

        ``amplitudes`` uses big-endian order: ``labels[0]`` is the most
        significant bit of the basis index.
        """
        k = len(labels)
        for lab in labels:
            if lab in self.labels:
                raise ValueError(f"qubit {lab!r} already exists")
        if amplitudes is None:
            new = np.zeros((2,) * k, dtype=complex)
            new[(0,) * k] = 1.0
        else:
            amps = np.asarray(amplitudes, dtype=complex).reshape(-1)
            if amps.size != 2**k:
                raise ValueError("amplitude vector has wrong length")
            nrm = np.linalg.norm(amps)
            if not np.isclose(nrm, 1.0, atol=1e-8):
                raise ValueError("amplitudes must be normalised")
            new = amps.reshape((2,) * k)
        self.psi = np.tensordot(self.psi, new, axes=0)
        self.labels.extend(labels)

    # ------------------------------------------------------------------ gates
    def apply_1q(self, gate: str | np.ndarray, q: str) -> None:
        u = GATES[gate] if isinstance(gate, str) else gate
        ax = self._axis(q)
        self.psi = np.moveaxis(np.tensordot(u, self.psi, axes=([1], [ax])), 0, ax)

    def apply_2q(self, u: np.ndarray, q1: str, q2: str) -> None:
        """Apply a 4x4 unitary with q1 as the most significant bit."""
        a1, a2 = self._axis(q1), self._axis(q2)
        u4 = u.reshape(2, 2, 2, 2)
        out = np.tensordot(u4, self.psi, axes=([2, 3], [a1, a2]))
        self.psi = np.moveaxis(out, [0, 1], [a1, a2])

    def cx(self, control: str, target: str) -> None:
        a_c, a_t = self._axis(control), self._axis(target)
        idx = [slice(None)] * self.num_qubits
        idx[a_c] = 1
        sub = self.psi[tuple(idx)]
        t_ax = a_t if a_t < a_c else a_t - 1
        self.psi[tuple(idx)] = np.flip(sub, axis=t_ax).copy()

    def permute(self, qubits: list[str], perm: np.ndarray) -> None:
        """Basis permutation |i> -> |perm[i]> on ``qubits`` (big-endian index)."""
        k = len(qubits)
        axes = [self._axis(q) for q in qubits]
        t = np.moveaxis(self.psi, axes, list(range(k)))
        shape = t.shape
        flat = t.reshape(2**k, -1)
        out = np.empty_like(flat)
        out[np.asarray(perm)] = flat
        self.psi = np.moveaxis(out.reshape(shape), list(range(k)), axes)

    def pauli(self, p: str, q: str) -> None:
        if p != "I":
            self.apply_1q(p, q)

    # ------------------------------------------------------------ measurement
    def prob_one(self, q: str) -> float:
        ax = self._axis(q)
        sub = np.take(self.psi, 1, axis=ax)
        return float(np.vdot(sub, sub).real)

    def measure(self, q: str, remove: bool = True) -> int:
        """Projective Z measurement. Optionally drop the measured qubit."""
        p1 = self.prob_one(q)
        bit = int(self.rng.random() < p1)
        ax = self._axis(q)
        sub = np.take(self.psi, bit, axis=ax)
        sub = sub / np.sqrt(p1 if bit else 1.0 - p1)
        if remove:
            self.psi = sub
            self.labels.pop(ax)
        else:
            new = np.zeros_like(self.psi)
            idx = [slice(None)] * self.num_qubits
            idx[ax] = bit
            new[tuple(idx)] = sub
            self.psi = new
        return bit

    def relabel(self, old: str, new: str) -> None:
        if new in self.labels:
            raise ValueError(f"qubit {new!r} already exists")
        self.labels[self._axis(old)] = new

    def vector(self, order: list[str]) -> np.ndarray:
        """Return the state vector of exactly the qubits in ``order``.

        All other live qubits must be in a product state with them (this is
        checked); the result uses big-endian order (order[0] = MSB).
        """
        if set(order) != set(self.labels):
            rest = [l for l in self.labels if l not in order]
            raise ValueError(f"qubits {rest} are still live; measure them first")
        perm = [self._axis(l) for l in order]
        return np.transpose(self.psi, perm).reshape(-1).copy()

    def sample_all(self, order: list[str], shots: int) -> np.ndarray:
        """Sample computational-basis outcomes (as integers) without collapse.

        Used only by the *fast* readout path; the faithful path measures one
        physical copy per shot.
        """
        p = np.abs(self.vector(order)) ** 2
        p = p / p.sum()
        return self.rng.choice(p.size, size=shots, p=p)
