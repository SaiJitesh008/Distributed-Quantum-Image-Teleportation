"""Noise model for the simulated quantum network.

All noise processes are Pauli channels, which is the standard abstraction used
by quantum-network simulators (NetSquid, SeQUeNCe) and in repeater analysis:

* ``link_fidelity`` F: every elementary EPR pair is a Werner state
  rho = w |Phi+><Phi+| + (1-w) I/4 with w = (4F-1)/3.
* ``gate_error`` p2: two-qubit depolarising error after each CNOT.
* ``meas_error`` pm: classical bit-flip of each measurement outcome.
* ``memory_error`` pmem: dephasing (Z) applied to every image qubit that is
  waiting in a node's memory while one other qubit is being teleported.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np

PAULIS = ("I", "X", "Y", "Z")
TWO_QUBIT_PAULIS = [(a, b) for a in PAULIS for b in PAULIS][1:]  # 15 non-identity


@dataclass(frozen=True)
class NoiseModel:
    link_fidelity: float = 1.0
    gate_error: float = 0.0
    meas_error: float = 0.0
    memory_error: float = 0.0

    @property
    def werner(self) -> float:
        return (4.0 * self.link_fidelity - 1.0) / 3.0

    @property
    def is_ideal(self) -> bool:
        return (
            self.link_fidelity >= 1.0
            and self.gate_error == 0.0
            and self.meas_error == 0.0
            and self.memory_error == 0.0
        )

    def to_dict(self) -> dict:
        return asdict(self)

    # -- samplers -----------------------------------------------------------
    def sample_link_pauli(self, rng: np.random.Generator) -> str:
        """Pauli applied to one half of |Phi+> to produce a Werner state."""
        if rng.random() < self.werner:
            return "I"
        return PAULIS[rng.integers(4)]

    def sample_gate_pauli(self, rng: np.random.Generator) -> tuple[str, str]:
        if self.gate_error > 0 and rng.random() < self.gate_error:
            return TWO_QUBIT_PAULIS[rng.integers(15)]
        return ("I", "I")

    def flip_measurement(self, bit: int, rng: np.random.Generator) -> int:
        if self.meas_error > 0 and rng.random() < self.meas_error:
            return bit ^ 1
        return bit

    def memory_flip(self, rng: np.random.Generator) -> bool:
        return self.memory_error > 0 and rng.random() < self.memory_error


IDEAL = NoiseModel()
