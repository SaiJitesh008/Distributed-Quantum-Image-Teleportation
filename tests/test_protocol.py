import numpy as np
import pytest

from qimtel.network import OwnershipError, QuantumNetwork, run_image_teleportation, teleport_qubit
from qimtel.noise import NoiseModel


def rand_state(n, rng):
    v = rng.normal(size=2**n) + 1j * rng.normal(size=2**n)
    return v / np.linalg.norm(v)


@pytest.mark.parametrize("n,hops", [(1, 1), (2, 1), (3, 2), (4, 3), (6, 4), (8, 2)])
def test_ideal_teleportation_is_exact(n, hops):
    rng = np.random.default_rng(n * 10 + hops)
    for trial in range(5):
        psi = rand_state(n, rng)
        net, reg = run_image_teleportation(psi, hops=hops, seed=trial)
        out = net.state.vector(reg)
        assert abs(np.vdot(psi, out)) ** 2 == pytest.approx(1.0, abs=1e-10)
        assert all(net.owner[q] == "Bob" for q in reg)


def test_resource_accounting_and_peak_width():
    psi = rand_state(8, np.random.default_rng(0))
    net, _ = run_image_teleportation(psi, hops=3, seed=1)
    r = net.resources
    assert r.ebits == 8 * 3
    assert r.swaps == 8 * 2
    assert r.classical_bits == 2 * (8 * 2 + 8)
    assert r.peak_live_qubits == 8 + min(2 * 3, 4)  # recycling + eager swapping: n + min(2h, 4), not 3n


def test_entangled_register_with_reference_survives():
    """Teleporting half of an entangled state preserves the entanglement (not just populations)."""
    rng = np.random.default_rng(3)
    psi = rand_state(4, rng)
    net = QuantumNetwork(path=["Alice", "R1", "Bob"], seed=5)
    reg = net.prepare("Alice", psi)
    ref, send = reg[:2], reg[2:]
    out = [teleport_qubit(net, q) for q in send]
    assert abs(np.vdot(psi, net.state.vector(ref + out))) ** 2 == pytest.approx(1.0)


def test_ownership_is_enforced():
    net = QuantumNetwork(path=["Alice", "Bob"], seed=0)
    reg = net.prepare("Alice", np.array([1, 0], dtype=complex))
    with pytest.raises(OwnershipError):
        net.measure("Bob", reg[0])
    with pytest.raises(OwnershipError):
        net.gate("Bob", "X", reg[0])
    with pytest.raises(ValueError):
        net.distribute_epr("Alice", "Alice")


def test_epr_only_between_neighbours():
    net = QuantumNetwork(path=["Alice", "R1", "Bob"], seed=0)
    with pytest.raises(ValueError):
        net.distribute_epr("Alice", "Bob")


def test_classical_log_contains_only_bits():
    psi = rand_state(3, np.random.default_rng(1))
    net, _ = run_image_teleportation(psi, hops=2, seed=2)
    for m in net.classical_log:
        assert set(m.bits) <= {0, 1}
        assert m.dst == "Bob"


def test_noise_degrades_fidelity():
    psi = rand_state(4, np.random.default_rng(2))
    fids = []
    for s in range(200):
        net, reg = run_image_teleportation(psi, hops=2, noise=NoiseModel(link_fidelity=0.9), seed=s)
        fids.append(abs(np.vdot(psi, net.state.vector(reg))) ** 2)
    assert 0.3 < np.mean(fids) < 0.95


def test_pauli_frame_tracking_equals_correction():
    """Measuring uncorrected qubits and XOR-ing with the x-frame gives the corrected statistics,
    while the raw outcomes alone are uniformly random."""
    psi = np.zeros(16)
    psi[5] = 1.0  # basis state |0101>
    raw_vals = set()
    for s in range(200):
        frames = []
        net, reg = run_image_teleportation(psi, hops=2, seed=s, frames=frames)
        raw = 0
        for q in reg:
            raw = (raw << 1) | net.measure("Bob", q)
        xmask = 0
        for x, _ in frames:
            xmask = (xmask << 1) | x
        assert raw ^ xmask == 5
        raw_vals.add(raw)
    assert len(raw_vals) == 16  # raw detector clicks are scrambled over all outcomes
