"""Noise-adaptive mitigation must not collapse at low fidelity (real two-laptop run: F=0.9, 6 nodes)."""
import numpy as np

from qimtel.analytics import (analytic_channel, apply_bitflip, flip_probability, inversion_noise_ratio,
                              invert_bitflip, mitigate_bitflip)
from qimtel.noise import NoiseModel
from qimtel.readout import psnr


def _score(img, p):
    v = np.sqrt(np.clip(p, 0, None))
    return psnr(img, (v / np.linalg.norm(v) * np.linalg.norm(img)).reshape(img.shape))


def test_q_for_the_real_run_matches_the_screen():
    q = flip_probability(analytic_channel(NoiseModel(link_fidelity=0.9), 5))
    assert abs(q - 0.256) < 0.001
    assert inversion_noise_ratio(8, q, 4096) > 50  # exact inverse is hopeless here


def test_adaptive_beats_exact_inverse_at_low_fidelity():
    rng = np.random.default_rng(0)
    img = rng.integers(20, 236, size=(16, 16)).astype(float)
    img[4:12, 4:12] = 240
    p = (img.ravel() / np.linalg.norm(img)) ** 2
    q = 0.256
    c = rng.multinomial(4096, apply_bitflip(p, q)).astype(float)
    corrected = _score(img, c / c.sum())
    exact = _score(img, invert_bitflip(c / c.sum(), q))
    adaptive, method = mitigate_bitflip(c, q)
    assert method.startswith("IBU")
    assert _score(img, adaptive) > exact + 5
    assert _score(img, adaptive) > corrected - 0.5


def test_adaptive_uses_exact_inverse_when_it_is_safe():
    rng = np.random.default_rng(1)
    p = rng.dirichlet(np.ones(4))
    c = rng.multinomial(512, apply_bitflip(p, 0.02)).astype(float)
    assert mitigate_bitflip(c, 0.02)[1] == "exact inverse"
