"""Ownership-enforcing model of a linear quantum network (Alice - repeaters - Bob).

Design rules that make the simulation *faithful* to a distributed setting:

1. Every qubit belongs to exactly one node. A node may only apply gates to,
   or measure, qubits it owns (``OwnershipError`` otherwise).
2. The only way a qubit changes owner is ``distribute_epr``: a node prepares a
   Bell pair and sends one half over a (noisy) quantum link to a *neighbour*.
   The image qubits themselves never travel over a quantum link.
3. The only information that flows between nodes is classical bits sent with
   ``send_classical``. Every message is logged, so the log is exactly what an
   eavesdropper on the classical channel could see.
4. No node can read amplitudes. Bob learns about the image only by measuring
   the qubits he holds, one physical copy per shot.

The global state vector lives in one process (as in SimulaQron or NetSquid),
but no protocol code ever touches it except through these node-scoped calls.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count

import numpy as np

from .noise import IDEAL, NoiseModel
from .statevector import LabelledState


class OwnershipError(RuntimeError):
    """A node tried to touch a qubit it does not hold."""


@dataclass
class ClassicalMessage:
    seq: int
    src: str
    dst: str
    kind: str
    bits: tuple[int, ...]


@dataclass
class ResourceCounter:
    ebits: int = 0  # elementary EPR pairs consumed
    swaps: int = 0  # Bell-state measurements at repeaters
    bsm: int = 0  # Bell-state measurements at the sender
    classical_bits: int = 0
    peak_live_qubits: int = 0

    def as_dict(self) -> dict:
        return dict(self.__dict__)


@dataclass
class QuantumNetwork:
    path: list[str]
    noise: NoiseModel = IDEAL
    seed: int | None = None
    owner: dict[str, str] = field(default_factory=dict)
    classical_log: list[ClassicalMessage] = field(default_factory=list)
    resources: ResourceCounter = field(default_factory=ResourceCounter)

    def __post_init__(self):
        if len(self.path) < 2 or len(set(self.path)) != len(self.path):
            raise ValueError("path needs >= 2 distinct nodes")
        self.rng = np.random.default_rng(self.seed)
        self.state = LabelledState(self.rng)
        self._ids = count()
        self._seq = count()

    # ----------------------------------------------------------- bookkeeping
    @property
    def hops(self) -> int:
        return len(self.path) - 1

    def _fresh(self, node: str, tag: str) -> str:
        return f"{node}.{tag}{next(self._ids)}"

    def _check(self, node: str, *qubits: str) -> None:
        for q in qubits:
            if self.owner.get(q) != node:
                raise OwnershipError(f"{node} does not hold qubit {q} (owner: {self.owner.get(q)})")

    def _track_peak(self) -> None:
        self.resources.peak_live_qubits = max(
            self.resources.peak_live_qubits, self.state.num_qubits
        )

    def qubits_of(self, node: str) -> list[str]:
        return [q for q in self.state.labels if self.owner.get(q) == node]

    # ----------------------------------------------------- node-local actions
    def prepare(self, node: str, amplitudes: np.ndarray, tag: str = "img") -> list[str]:
        """``node`` prepares a register in the given state (e.g. a QPIE image)."""
        n = int(np.log2(len(amplitudes)))
        if 2**n != len(amplitudes):
            raise ValueError("amplitude vector length must be a power of 2")
        labels = [self._fresh(node, tag) for _ in range(n)]
        self.state.add_qubits(labels, amplitudes)
        for q in labels:
            self.owner[q] = node
        self._track_peak()
        return labels

    def gate(self, node: str, g: str, q: str) -> None:
        self._check(node, q)
        self.state.pauli(g, q) if g in "IXYZ" else self.state.apply_1q(g, q)

    def cx(self, node: str, control: str, target: str) -> None:
        self._check(node, control, target)
        self.state.cx(control, target)
        p1, p2 = self.noise.sample_gate_pauli(self.rng)
        self.state.pauli(p1, control)
        self.state.pauli(p2, target)

    def permute(self, node: str, qubits: list[str], perm: np.ndarray) -> None:
        """A local reversible classical gate (e.g. a modular adder) on ``node``'s qubits."""
        self._check(node, *qubits)
        self.state.permute(qubits, perm)

    def new_ancilla(self, node: str, tag: str = "anc") -> str:
        q = self._fresh(node, tag)
        self.state.add_qubits([q])
        self.owner[q] = node
        self._track_peak()
        return q

    def measure(self, node: str, q: str) -> int:
        self._check(node, q)
        bit = self.state.measure(q, remove=True)
        del self.owner[q]
        return self.noise.flip_measurement(bit, self.rng)

    def bell_measure(self, node: str, a: str, b: str) -> tuple[int, int]:
        """Bell-state measurement on two local qubits -> (z_bit, x_bit)."""
        self.cx(node, a, b)
        self.gate(node, "H", a)
        z_bit = self.measure(node, a)
        x_bit = self.measure(node, b)
        return z_bit, x_bit

    # ------------------------------------------------------- link primitives
    def distribute_epr(self, u: str, v: str) -> tuple[str, str]:
        """Neighbouring nodes u,v end up sharing one (Werner-noisy) EPR pair."""
        iu, iv = self.path.index(u), self.path.index(v)
        if abs(iu - iv) != 1:
            raise ValueError(f"{u} and {v} are not neighbours on the path")
        qa, qb = self._fresh(u, "epr"), self._fresh(u, "epr")
        self.state.add_qubits([qa, qb])
        self.owner[qa] = self.owner[qb] = u
        self.state.apply_1q("H", qa)
        self.state.cx(qa, qb)
        # half qb travels over the quantum link to v; link noise acts on it
        self.state.pauli(self.noise.sample_link_pauli(self.rng), qb)
        new_label = self._fresh(v, "epr")
        self.state.relabel(qb, new_label)
        del self.owner[qb]
        self.owner[new_label] = v
        self.resources.ebits += 1
        self._track_peak()
        return qa, new_label

    def send_classical(self, src: str, dst: str, kind: str, bits: tuple[int, ...]) -> tuple[int, ...]:
        msg = ClassicalMessage(next(self._seq), src, dst, kind, tuple(int(b) for b in bits))
        self.classical_log.append(msg)
        self.resources.classical_bits += len(bits)
        return msg.bits


# ============================================================== protocols ===

def establish_end_to_end_pair(net: QuantumNetwork) -> tuple[str, str, int, int]:
    """Entanglement swapping along the whole path.

    Returns (alice_half, bob_half, x_frame, z_frame): Bob's half differs from a
    perfect |Phi+> partner by X^x Z^z, which Bob learns *only* from the
    classical messages the repeaters send him.
    """
    bob = net.path[-1]
    # Swap as soon as each new link exists (left to right). The physics is identical to
    # creating every link first, but at most two links are alive at a time, so the
    # simulator holds n + min(2h, 4) qubits instead of n + 2h.
    a_half, right = net.distribute_epr(net.path[0], net.path[1])
    x_frame = z_frame = 0
    for i, repeater in enumerate(net.path[1:-1], start=1):
        left_half = right
        right_half, right = net.distribute_epr(repeater, net.path[i + 1])
        z_bit, x_bit = net.bell_measure(repeater, left_half, right_half)
        net.resources.swaps += 1
        zb, xb = net.send_classical(repeater, bob, "swap", (z_bit, x_bit))
        x_frame ^= xb
        z_frame ^= zb
    return a_half, right, x_frame, z_frame


def teleport_qubit(net: QuantumNetwork, q: str, frames: list | None = None) -> str:
    """Teleport Alice's qubit ``q`` to Bob through the repeater chain.

    By default Bob applies the Pauli correction to his qubit. If a ``frames``
    list is given, Bob instead *tracks* the correction classically (Pauli-frame
    tracking): the pending (x, z) pair is appended to ``frames`` and the qubit
    is left uncorrected. For a computational-basis read-out Bob then simply
    XORs his outcome with x, which is exactly equivalent.
    """
    alice, bob = net.path[0], net.path[-1]
    a_half, b_half, x_frame, z_frame = establish_end_to_end_pair(net)
    z_bit, x_bit = net.bell_measure(alice, q, a_half)
    net.resources.bsm += 1
    zb, xb = net.send_classical(alice, bob, "teleport", (z_bit, x_bit))
    if frames is not None:
        frames.append((xb ^ x_frame, zb ^ z_frame))
        return b_half
    # Bob's Pauli-frame correction, using only received classical bits
    if xb ^ x_frame:
        net.gate(bob, "X", b_half)
    if zb ^ z_frame:
        net.gate(bob, "Z", b_half)
    return b_half


def teleport_register(net: QuantumNetwork, register: list[str], frames: list | None = None) -> list[str]:
    """Teleport a whole register qubit-by-qubit; returns Bob's labels in order."""
    alice, bob = net.path[0], net.path[-1]
    for q in register:
        net._check(alice, q)
    received: list[str] = []
    for i, q in enumerate(register):
        received.append(teleport_qubit(net, q, frames))
        if net.noise.memory_error > 0:
            # qubits waiting in memory (not yet sent / already received) dephase
            for w in register[i + 1:] + received[:-1]:
                if net.noise.memory_flip(net.rng):
                    net.state.pauli("Z", w)
    return received


def run_image_teleportation(
    amplitudes: np.ndarray,
    hops: int = 1,
    noise: NoiseModel = IDEAL,
    seed: int | None = None,
    frames: list | None = None,
) -> tuple[QuantumNetwork, list[str]]:
    """Alice prepares ``amplitudes`` and teleports it to Bob over ``hops`` links."""
    path = ["Alice"] + [f"R{i}" for i in range(1, hops)] + ["Bob"]
    net = QuantumNetwork(path=path, noise=noise, seed=seed)
    reg = net.prepare("Alice", amplitudes)
    bob_reg = teleport_register(net, reg, frames)
    return net, bob_reg
