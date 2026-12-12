"""The fast readout path must reproduce the faithful node-by-node protocol."""
import numpy as np
from scipy import stats

from qimtel.encodings import encode_qpie
from qimtel.noise import NoiseModel
from qimtel.readout import teleport_and_measure


def _chi2_same(c1, c2):
    mask = (c1 + c2) > 0
    table = np.vstack([c1[mask], c2[mask]])
    return stats.chi2_contingency(table).pvalue


def test_fast_equals_faithful_noisy():
    img = np.array([[10, 200, 40, 90], [255, 0, 30, 60], [80, 80, 120, 5], [33, 170, 210, 99]], float)
    enc = encode_qpie(img)
    noise = NoiseModel(link_fidelity=0.9)
    a = teleport_and_measure(enc, 3000, hops=2, noise=noise, mode="faithful", seed=1)
    b = teleport_and_measure(enc, 3000, hops=2, noise=noise, mode="fast", seed=2)
    assert _chi2_same(a.counts, b.counts) > 1e-3
    assert a.resources["peak_live_qubits"] == 4 + 2 * 2
