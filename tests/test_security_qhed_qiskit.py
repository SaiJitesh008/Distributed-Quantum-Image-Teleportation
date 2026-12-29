import numpy as np
import pytest

from qimtel import security
from qimtel.qhed import distributed_edge_detection


def test_legacy_blind_receiver_is_broken():
    y, x = np.mgrid[0:8, 0:8]
    img = ((x * 3 + y * 5) * 4.0 + 10).clip(0, 255)
    rng = np.random.default_rng(0)
    mags, _ = security.legacy_scrambled_magnitudes(img, rng)
    rec, _ = security.legacy_attack(mags, 8)
    # recovered exactly, up to a mirror flip (XOR with all-ones on the row or column bits)
    orientations = [img, img[::-1], img[:, ::-1], img[::-1, ::-1]]
    assert any(np.allclose(rec, o, atol=1e-6) for o in orientations)


def test_classical_bits_are_uniform_and_image_independent():
    imgs = [np.full((4, 4), 200.0), np.eye(4) * 255]
    st = security.classical_channel_statistics(imgs, runs_per_image=150, hops=2)
    assert abs(st["fraction_ones"] - 0.5) < 0.03
    assert st["image_independence_p_value"] > 1e-3


def test_qhed_at_receiver_finds_edges():
    img = np.zeros((8, 8))
    img[2:6, 2:6] = 200
    r = distributed_edge_detection(img, 3000, hops=2, mode="fast", seed=0)
    for d in ("horizontal", "vertical"):
        assert np.corrcoef(r[d].ravel(), r[d + "_exact"].ravel())[0, 1] > 0.95


def test_qiskit_dynamic_circuit_teleports():
    pytest.importorskip("qiskit_aer")
    from qimtel.qiskit_circuits import build_teleportation_circuit, run_on_aer

    rng = np.random.default_rng(4)
    a = rng.random(4)
    a /= np.linalg.norm(a)
    dist = run_on_aer(a, hops=2, shots=20000)
    assert 0.5 * np.abs(dist - a**2).sum() < 0.02
    assert build_teleportation_circuit(a, hops=2).num_qubits == 2 * 2 + 2 * 2 - 1
