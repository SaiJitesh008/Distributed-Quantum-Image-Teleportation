"""Hardware-ready Qiskit dynamic circuits for image teleportation over a repeater chain.

The circuit uses mid-circuit measurement, classical feed-forward (``if_test``)
and qubit reset, which IBM Quantum backends support as "dynamic circuits".
Link and repeater qubits are recycled with ``reset`` so the width is
2n + 2h - 1 qubits (n image qubits at Alice, n output qubits at Bob, and
2h - 1 reusable link/repeater qubits), instead of 3n for the legacy circuit.
"""
from __future__ import annotations

import numpy as np
from qiskit import ClassicalRegister, QuantumCircuit, QuantumRegister


def build_teleportation_circuit(amplitudes: np.ndarray, hops: int = 1, measure_output: bool = True) -> QuantumCircuit:
    amps = np.asarray(amplitudes, dtype=complex)
    n = int(np.log2(amps.size))
    alice = QuantumRegister(n, "alice")
    bob = QuantumRegister(n, "bob")
    a_link = QuantumRegister(1, "a_link")
    reps = QuantumRegister(2 * (hops - 1), "rep") if hops > 1 else None
    regs = [alice, a_link] + ([reps] if reps is not None else []) + [bob]
    qc = QuantumCircuit(*regs)
    # Qiskit's initialize maps amplitude index j to qubits with alice[0] as the
    # least-significant bit; bob[i] receives alice[i], so measuring bob into
    # the 'image' register reproduces index j unchanged.
    qc.initialize(amps, list(alice))

    for i in range(n):
        tq = alice[i]
        out = bob[i]
        # chain of link qubits: a_link, (rep L, rep R)*, out
        chain = [a_link[0]]
        if reps is not None:
            chain += list(reps)
        chain.append(out)
        qc.reset(chain[:-1])
        # elementary EPR pairs on each hop: (chain[0],chain[1]), (chain[2],chain[3]) ...
        for k in range(hops):
            qc.h(chain[2 * k])
            qc.cx(chain[2 * k], chain[2 * k + 1])
        # entanglement swapping at each repeater, feed-forward to Bob
        for k in range(hops - 1):
            l, r = chain[2 * k + 1], chain[2 * k + 2]
            cz, cx_ = ClassicalRegister(1, f"sw{i}_{k}z"), ClassicalRegister(1, f"sw{i}_{k}x")
            qc.add_register(cz, cx_)
            qc.cx(l, r)
            qc.h(l)
            qc.measure(l, cz[0])
            qc.measure(r, cx_[0])
            with qc.if_test((cx_[0], 1)):
                qc.x(out)
            with qc.if_test((cz[0], 1)):
                qc.z(out)
        # Alice's Bell measurement of image qubit with her link half
        mz, mx = ClassicalRegister(1, f"tp{i}z"), ClassicalRegister(1, f"tp{i}x")
        qc.add_register(mz, mx)
        qc.cx(tq, a_link[0])
        qc.h(tq)
        qc.measure(tq, mz[0])
        qc.measure(a_link[0], mx[0])
        with qc.if_test((mx[0], 1)):
            qc.x(out)
        with qc.if_test((mz[0], 1)):
            qc.z(out)
    if measure_output:
        res = ClassicalRegister(n, "image")
        qc.add_register(res)
        qc.measure(bob, res)
    return qc


def run_on_aer(amplitudes: np.ndarray, hops: int = 1, shots: int = 8192, depol_2q: float = 0.0,
               seed: int = 1234) -> np.ndarray:
    """Execute on qiskit-aer (optionally with 2-qubit depolarising noise).

    Returns the empirical distribution over image indices in *big-endian*
    order, directly comparable with |amplitudes|^2.
    """
    from qiskit import transpile
    from qiskit_aer import AerSimulator
    from qiskit_aer.noise import NoiseModel as AerNoise, depolarizing_error

    qc = build_teleportation_circuit(amplitudes, hops)
    noise = None
    if depol_2q > 0:
        noise = AerNoise()
        noise.add_all_qubit_quantum_error(depolarizing_error(depol_2q, 2), ["cx"])
    sim = AerSimulator(noise_model=noise, seed_simulator=seed)
    tqc = transpile(qc, sim, optimization_level=0)
    counts = sim.run(tqc, shots=shots).result().get_counts()
    n = int(np.log2(len(amplitudes)))
    dist = np.zeros(2**n)
    for key, c in counts.items():
        image_bits = key.split(" ")[0]  # last-added register is printed first
        dist[int(image_bits, 2)] += c
    return dist / dist.sum()
