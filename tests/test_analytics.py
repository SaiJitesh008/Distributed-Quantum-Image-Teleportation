import numpy as np
import pytest

from qimtel import analytics
from qimtel.network import run_image_teleportation
from qimtel.noise import NoiseModel


def test_werner_chain_matches_monte_carlo_channel():
    for F, hops in [(0.95, 1), (0.9, 2), (0.97, 3)]:
        exact = analytics.analytic_channel(NoiseModel(link_fidelity=F), hops)
        est = analytics.estimate_channel(NoiseModel(link_fidelity=F), hops, trials=6000, seed=1)
        for p in "IXYZ":
            assert est[p] == pytest.approx(exact[p], abs=0.02)


def test_image_fidelity_formula_matches_trajectories():
    rng = np.random.default_rng(0)
    psi = rng.random(16)
    psi = psi / np.linalg.norm(psi)
    noise = NoiseModel(link_fidelity=0.93)
    hops = 2
    exact = analytics.image_fidelity(psi, analytics.analytic_channel(noise, hops))
    fids = []
    for s in range(3000):
        net, reg = run_image_teleportation(psi, hops=hops, noise=noise, seed=s)
        fids.append(abs(np.vdot(psi, net.state.vector(reg))) ** 2)
    assert np.mean(fids) == pytest.approx(exact, abs=0.015)
    assert exact >= analytics.fidelity_lower_bound(4, analytics.analytic_channel(noise, hops))


def test_bitflip_inverse_is_exact():
    rng = np.random.default_rng(1)
    p = rng.random(64)
    p /= p.sum()
    noisy = analytics.apply_bitflip(p, 0.12)
    assert np.allclose(analytics.invert_bitflip(noisy, 0.12), p, atol=1e-12)


def test_simplex_projection():
    v = np.array([0.7, 0.5, -0.2])
    out = analytics.project_simplex(v)
    assert out.min() >= 0 and out.sum() == pytest.approx(1.0)


def test_gate_noise_channel_is_pauli_and_worse():
    clean = analytics.estimate_channel(NoiseModel(0.98), 2, trials=3000, seed=2)
    dirty = analytics.estimate_channel(NoiseModel(0.98, gate_error=0.02, meas_error=0.01), 2, trials=3000, seed=2)
    assert sum(dirty.values()) == pytest.approx(1.0)
    assert dirty["I"] < clean["I"]
