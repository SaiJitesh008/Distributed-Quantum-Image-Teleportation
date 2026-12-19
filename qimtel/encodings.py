"""Quantum image encodings and their computational-basis read-out.

Conventions (big-endian, position qubits first):
    position index  p = row * N + col,   N = image side (power of two)
    QPIE : |psi> = sum_p c_p |p>,                     n = 2 log2 N qubits
    FRQI : |psi> = 1/N sum_p |p>(cos t_p|0> + sin t_p|1>),   n = 2 log2 N + 1
    NEQR : |psi> = 1/N sum_p |p>|g_p>,  g_p in 0..255,  n = 2 log2 N + 8

References: QPIE - Yao et al., PRX 7, 031041 (2017); FRQI - Le, Dong, Hirota,
QIP 10, 63 (2011); NEQR - Zhang et al., QIP 12, 2833 (2013).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class Encoded:
    name: str
    amplitudes: np.ndarray
    side: int
    num_qubits: int
    side_info: dict  # classical data Bob needs (sent over the classical channel)


def _check_image(img: np.ndarray) -> np.ndarray:
    img = np.asarray(img, dtype=float)
    if img.ndim != 2 or img.shape[0] != img.shape[1]:
        raise ValueError("image must be square")
    n = img.shape[0]
    if n & (n - 1):
        raise ValueError("image side must be a power of two")
    if img.min() < 0 or img.max() > 255:
        raise ValueError("pixel values must be in [0, 255]")
    return img


def position_qubits(side: int) -> int:
    return 2 * int(np.log2(side))


# ------------------------------------------------------------------ QPIE ---

def encode_qpie(img: np.ndarray) -> Encoded:
    img = _check_image(img)
    flat = img.reshape(-1)
    norm = float(np.linalg.norm(flat))
    if norm == 0:
        amps = np.ones_like(flat) / np.sqrt(flat.size)
    else:
        amps = flat / norm
    return Encoded("QPIE", amps.astype(complex), img.shape[0], position_qubits(img.shape[0]),
                   {"norm": norm})


def decode_qpie(prob: np.ndarray, enc_side: int, side_info: dict) -> np.ndarray:
    """Pixels from an (estimated) basis distribution: g_p = ||g|| sqrt(P(p))."""
    prob = np.clip(np.asarray(prob, dtype=float), 0, None)
    if prob.sum() > 0:
        prob = prob / prob.sum()
    img = np.sqrt(prob) * side_info["norm"]
    return np.clip(img, 0, 255).reshape(enc_side, enc_side)


# ------------------------------------------------------------------ FRQI ---

def encode_frqi(img: np.ndarray) -> Encoded:
    img = _check_image(img)
    flat = img.reshape(-1)
    theta = flat / 255.0 * (np.pi / 2)
    amps = np.empty(2 * flat.size, dtype=complex)
    amps[0::2] = np.cos(theta)
    amps[1::2] = np.sin(theta)
    amps /= np.sqrt(flat.size)
    return Encoded("FRQI", amps, img.shape[0], position_qubits(img.shape[0]) + 1, {})


def decode_frqi(prob: np.ndarray, enc_side: int, side_info: dict) -> np.ndarray:
    prob = np.clip(np.asarray(prob, dtype=float), 0, None).reshape(-1, 2)
    tot = prob.sum(axis=1)
    sin2 = np.divide(prob[:, 1], tot, out=np.zeros_like(tot), where=tot > 0)
    theta = np.arcsin(np.sqrt(np.clip(sin2, 0, 1)))
    return (theta / (np.pi / 2) * 255.0).reshape(enc_side, enc_side)


# ------------------------------------------------------------------ NEQR ---

def encode_neqr(img: np.ndarray) -> Encoded:
    img = _check_image(img)
    flat = np.rint(img.reshape(-1)).astype(int)
    amps = np.zeros(flat.size * 256, dtype=complex)
    amps[np.arange(flat.size) * 256 + flat] = 1.0 / np.sqrt(flat.size)
    return Encoded("NEQR", amps, img.shape[0], position_qubits(img.shape[0]) + 8, {})


def decode_neqr(prob: np.ndarray, enc_side: int, side_info: dict) -> np.ndarray:
    """Bit-wise majority vote of the 8 colour qubits at each position."""
    prob = np.clip(np.asarray(prob, dtype=float), 0, None).reshape(-1, 256)
    tot = prob.sum(axis=1)
    colours = np.arange(256)
    out = np.zeros(prob.shape[0])
    for b in range(8):
        bit = (colours >> b) & 1
        p_one = prob @ bit
        out += (p_one > 0.5 * tot) * (1 << b)
    return out.reshape(enc_side, enc_side)


ENCODERS = {"qpie": encode_qpie, "frqi": encode_frqi, "neqr": encode_neqr}
DECODERS = {"QPIE": decode_qpie, "FRQI": decode_frqi, "NEQR": decode_neqr}


def decode(enc: Encoded, prob: np.ndarray) -> np.ndarray:
    return DECODERS[enc.name](prob, enc.side, enc.side_info)


def qubit_table(side: int) -> dict[str, int]:
    pq = position_qubits(side)
    return {"QPIE": pq, "FRQI": pq + 1, "NEQR": pq + 8}
