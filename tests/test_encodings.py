import numpy as np
import pytest

from qimtel.encodings import decode, encode_frqi, encode_neqr, encode_qpie, qubit_table


IMG = np.array([[0, 64, 128, 255], [255, 128, 64, 0], [10, 20, 30, 40], [200, 210, 220, 230]], float)


@pytest.mark.parametrize("enc_fn", [encode_qpie, encode_frqi, encode_neqr])
def test_exact_roundtrip(enc_fn):
    enc = enc_fn(IMG)
    assert np.linalg.norm(enc.amplitudes) == pytest.approx(1.0)
    assert enc.amplitudes.size == 2**enc.num_qubits
    rec = decode(enc, np.abs(enc.amplitudes) ** 2)
    assert np.allclose(rec, IMG, atol=1e-6)


def test_qubit_counts():
    assert qubit_table(16) == {"QPIE": 8, "FRQI": 9, "NEQR": 16}


def test_rejects_bad_images():
    with pytest.raises(ValueError):
        encode_qpie(np.zeros((3, 3)))
    with pytest.raises(ValueError):
        encode_qpie(np.zeros((4, 8)))
