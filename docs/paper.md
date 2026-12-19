# Teleporting Quantum Images Through Entanglement-Swapping Repeater Chains: A Faithful Simulation, an Exact Noise Model, and an Honest Resource Analysis

*Technical report accompanying the `qimtel` code base. Every number below is produced by `python experiments/run_all.py` (results in `experiments/results/`, figures in `experiments/figures/`).*

## Abstract

Quantum image representations such as QPIE, FRQI and NEQR store a 2^k-pixel image in O(k) qubits, which makes images an attractive payload for quantum networks. Most "quantum image teleportation" demonstrations stay inside one simulator process, though. The receiver reads the teleported state vector directly, which is physically impossible, and the cost of turning the received state back into pixels is never counted. We build an ownership-enforcing network simulator. Nodes may touch only their own qubits, only classical bits cross between nodes, and the receiver learns the image only by measuring teleported copies. With it we teleport QPIE, FRQI and NEQR images through an h-hop entanglement-swapping repeater chain. Our contributions are:

1. A proof that, for Clifford teleportation with Pauli noise, the end-to-end map on an n-qubit image is a product of n identical single-qubit Pauli channels. With Werner links this channel is depolarising with parameter w^h. We use this to give a closed form for image fidelity.
2. A consequence for read-out. The receiver's computational-basis statistics are the ideal ones passed through n binary symmetric channels, which a Walsh–Hadamard-diagonal inverse undoes exactly. This **channel-inversion mitigation** lifts QPIE read-out from a noise floor of about 20 dB to 33 dB (1 hop, F = 0.97).
3. A qubit-recycling schedule with eager swapping. It needs n + min(2h, 4) live qubits instead of the 3n of the monolithic circuit. A 16×16 image drops from 256 MiB to at most 64 KiB of state, and 64×64 images become feasible.
4. An end-to-end resource analysis, with a negative result. Reading a teleported image out always costs more EPR pairs than the image has classical bits. NEQR, despite using twice the qubits, reaches exact read-out with about 8× fewer copies than QPIE needs for 30 dB. We then show where teleportation does pay. The receiver runs quantum edge detection (QHED) on the teleported state and never reconstructs the image.
5. A security audit of the common "blind receiver" demo pattern. Sending the uncorrected receiver state vector leaks the image, which we recover without the key. In the faithful model the classical channel is a one-time pad: the bits are uniform and independent of the image.

## 1. Background and related work

**Quantum image representations.** FRQI encodes intensity in the angle of one colour qubit attached to a position register (Le, Dong & Hirota, *QIP* 10, 2011). NEQR stores the 8-bit intensity in a basis-state colour register (Zhang et al., *QIP* 12, 2013). QPIE stores normalised intensities directly as amplitudes (Yao et al., *PRX* 7, 031041, 2017), using 2 log2 N qubits for an N×N image. Yao et al. also introduced the quantum Hadamard edge detector (QHED) that we run at the receiver. A survey of the field is in arXiv:2203.01831.

**Teleportation and repeaters in hardware.**
- Hermans et al. teleported a qubit between non-neighbouring nodes of a three-node NV-centre network using entanglement swapping at an intermediate node (*Nature* 605, 663, 2022).
- Main et al. teleported a controlled-Z gate between two trapped-ion modules and ran a distributed Grover search (*Nature* 638, 2025).
- High-dimensional (qutrit) teleportation was shown by Luo et al. (*PRL* 123, 070505, 2019) and Hu et al. (arXiv:1904.12249).
- Qiu, Guo & Chen reported teleportation of optical images through transverse spatial entanglement and OAM qutrits (arXiv:2112.03764).

That last result is a *continuous-variable/spatial-mode* optical teleporter. Our work instead targets *qubit-register* image encodings over a repeater network.

**Repeater-chain noise.** Swapping Werner states multiplies their Werner parameters. Twirled (Pauli) approximations of repeater chains are standard and accurate (see arXiv:2509.16689). We use these facts and extend them from a single qubit to an entangled multi-qubit register teleported qubit by qubit.

**Network simulators.** NetSquid (arXiv:2010.12535), SeQUeNCe (arXiv:2009.12000) and QuNetSim (arXiv:2003.06397) model hardware timing, discrete events and protocol stacks in detail (review: arXiv:2408.11993). `qimtel` is far smaller. It is built around one workload, image payloads, and adds what those tools do not provide out of the box: image encodings, shot-limited read-out, the product-channel analysis, mitigation and the receiver-side image processing.

**Gap addressed.** We found no prior work that (i) teleports a quantum image register through a repeater chain under physically enforced node separation, (ii) derives the exact channel the *image* experiences, and (iii) counts the full cost in copies and EPR pairs of using the teleported image.

## 2. System model

**Network.** The network is a path Alice – R1 – … – R(h−1) – Bob.
- Every qubit has an owner, and a node may apply gates to or measure only qubits it owns (`OwnershipError` otherwise).
- A qubit changes owner only when a node creates a Bell pair and sends one half to a neighbour over a noisy link.
- All other communication is classical bits, and every message is logged as the eavesdropper's view.

**Protocol for one image qubit q.**
1. Every link shares a Werner pair.
2. Each repeater makes a Bell-state measurement (BSM) on its two halves and sends (z, x) to Bob.
3. Alice makes a BSM on (q, her half) and sends (z, x) to Bob.
4. Bob applies X^(Σx) Z^(Σz) to his half.

The register is teleported qubit by qubit. Every measured qubit is projected out of the state, and each repeater swaps as soon as its next link exists, so the simulator never holds more than **n + min(2h, 4)** qubits (`tests/test_protocol.py::test_resource_accounting_and_peak_width`).

**Read-out.** Each shot is a fresh copy: Alice re-prepares the image, it is teleported, and Bob measures all n qubits once. The estimators are:
- QPIE: ĝ_p = ‖g‖ √(P̂(p)).
- FRQI: θ̂_p from the fraction of colour-qubit 1s.
- NEQR: a bit-wise majority vote per position.

The norm ‖g‖ (QPIE) is one classical float of side information.

**Noise model.** Werner links of fidelity F, two-qubit depolarising error after each CNOT, measurement bit-flips, and memory dephasing.

## 3. Theory

**Lemma 1 (product Pauli channel).** Suppose every noise process is a Pauli channel and the protocol is the Clifford circuit above. Then teleporting an n-qubit register over h hops implements Λ^{⊗n} for one single-qubit Pauli channel Λ that does not depend on the register state.

*Sketch.* In each trajectory, every noise event is a Pauli operator inserted into a Clifford circuit. Moving it to the end gives a Pauli on Bob's output qubit, possibly flipping recorded measurement bits, and a flipped bit just makes Bob apply the wrong Pauli. The output is therefore P·|ψ⟩ for a Pauli P whose distribution depends only on the noise, not on the input. Each image qubit is teleported with fresh link pairs and fresh, independent noise, and the circuit for qubit i touches no other image qubit. The joint map is therefore the tensor product, even though the register itself is entangled. ∎

**Corollary 1 (Werner links).** With link noise only, Λ is depolarising with parameter w_eff = w^h, where w = (4F − 1)/3. Its error probabilities are p_I = (1 + 3w^h)/4 and p_X = p_Y = p_Z = (1 − w^h)/4. Image fidelity is F_img = ⟨ψ|Λ^{⊗n}(ψ)|ψ⟩. We evaluate it exactly by applying Λ to the 2^n × 2^n density matrix. The no-error term gives the lower bound F_img ≥ p_I^n.

**Corollary 2 (read-out channel and its inverse).** Z errors are invisible in the computational basis. Bob's outcome distribution is therefore P_out = T^{⊗n} P_in with T = [[1−q, q], [q, 1−q]] and q = p_X + p_Y. For q < 1/2, T is invertible: in the Walsh–Hadamard basis each coefficient is scaled by (1 − 2q)^{|s|}. We apply T^{−1, ⊗n} to the empirical histogram and project onto the probability simplex. Bob knows q from link calibration, so this is local classical post-processing. The cost is variance amplification by up to (1 − 2q)^{−n}, which is why mitigation helps only above a few thousand shots.

## 4. Results

### 4.1 The fast model equals the faithful protocol (E1, `e1_equivalence.csv`)

Over 4,000 faithful shots for every combination of hops ∈ {1, 2, 3} and F ∈ {1, 0.95, 0.9}, the total-variation distance between Bob's histogram and the model distribution of Corollary 2 is 0.042–0.053. A sample drawn from the model itself gives 0.040–0.047, so the difference is pure sampling noise. A χ² test between the faithful and fast pipelines appears in `tests/test_equivalence.py`.

### 4.2 Image fidelity versus link quality (E2, `e2_fidelity_vs_link.png`)

For the 16×16 test image (8 qubits), image fidelity falls quickly with hops. At F = 0.97 it is 0.83, 0.70, 0.59 and 0.50 for 1–4 hops. At F = 0.94 it is 0.69, 0.49, 0.35 and 0.26. Monte-Carlo trajectories (3,000 per point) agree with the closed form within two standard errors: 0.830 ± 0.007 vs 0.834, 0.538 ± 0.009 vs 0.550, and 0.702 ± 0.008 vs 0.700.

### 4.3 Cost of reading the image out (E3, `e3_psnr_vs_shots.png`)

PSNR in dB on the 16×16 photo, ideal network:

| Copies | 2^10 | 2^12 | 2^14 | 2^16 | 2^18 |
|---|---|---|---|---|---|
| QPIE (8 qubits) | 16.2 | 21.7 | 27.6 | 33.4 | 39.7 |
| FRQI (9 qubits) | 14.1 | 20.8 | 27.0 | 33.9 | 40.0 |
| NEQR (16 qubits) | 20.9 | exact | exact | exact | exact |

QPIE and FRQI gain about 3 dB per doubling of copies, the √shots statistical limit. NEQR becomes *exact* once every position has been sampled. That takes about N² ln N² copies (coupon collector), about 2^11–2^12 here, and holds on all three test images.

Exact NEQR read-out costs 4,096 × 16 = 65,536 EPR pairs per hop. That is 32× more than the 2,048 bits needed to send the pixels classically. QPIE needs about 2^21 EPR pairs for 40 dB.

**Teleporting an image only so that the receiver can look at it is never resource-efficient.** This is the conclusion that "exponential compression" claims usually leave out. QPIE's compression applies to *storage*, not to *read-out*.

### 4.4 Noise and channel-inversion mitigation (E4, `e4_mitigation.png`)

QPIE with F = 0.97. Raw read-out saturates at a noise floor, and mitigation removes it:

| Hops | q | Raw PSNR @ 2^18 | Mitigated PSNR @ 2^18 |
|---|---|---|---|
| 1 | 0.020 | 19.9 | **32.8** |
| 2 | 0.039 | 16.6 | **30.8** |
| 4 | 0.075 | 13.8 | **28.0** |
| 2 (F = 0.92) | 0.101 | 12.6 | **25.8** |

Below about 2^11 copies, mitigation hurts slightly because of variance amplification. NEQR's majority vote is intrinsically robust to bit-flips: it still reaches exact read-out at 2–4 hops, just with more copies.

### 4.5 Where teleportation pays: edge detection at the receiver (E6, `e6_qhed_edges.png`)

Bob appends an ancilla in |+⟩, applies a controlled cyclic shift by s (s = 1 for horizontal, s = N for vertical), applies H to the ancilla and measures it. Outcome 1 leaves amplitudes (c_j − c_{j−s})/2, which is the gradient image. Over 2 hops the correlation between Bob's edge map and the classical |∇g| is:

| Copies | 2^10 | 2^12 | 2^14 | 2^16 |
|---|---|---|---|---|
| Ideal | 0.60 | 0.88 | 0.96 | 0.99 |
| F = 0.97 | 0.36 | 0.58 | 0.70 | 0.80 |

A faithful node-by-node run with 8,000 copies gives 0.94, matching the fast path's 0.93 at 8,192 copies.

Bob obtains edge locations without ever reconstructing the image. Alice's image never leaves her lab in classical form, and Bob receives only what the processing extracts. This is the intended role of teleportation in a quantum network: moving quantum data to where it will be *processed*.

### 4.6 Security (E5, `e5_security.json`)

*Legacy pattern.* The original demo sent Bob's uncorrected amplitudes over a classical socket. A Pauli frame X^x Z^z only XORs basis indices with x and flips signs, so |a| is the image with its pixel indices XOR-permuted. We tried all 2^n masks and kept the minimum-total-variation image. That recovered 5 of 6 test images exactly, up to an unavoidable mirror flip, with no key. The sixth (a 16×16 symmetric diamond) fails only because many permutations tie on smoothness.

*Faithful model.* Across 86,400 classical bits from three different images, the fraction of 1s is 0.5013 (χ² uniformity p = 0.43), and a contingency test finds no dependence on the image (p = 0.12). Without Bob's qubits, an eavesdropper on the classical channel learns nothing. This is the standard quantum one-time-pad property of teleportation, now actually exhibited by the system.

### 4.7 Hardware path (E7, `e7_qiskit.csv`)

`qimtel.qiskit_circuits` emits dynamic circuits with mid-circuit measurement, `if_test` feed-forward and `reset`-based recycling (2n + 2h − 1 qubits).

| Image, hops | Qubits | CX gates | TV distance, ideal | TV distance, 1% 2q depolarising |
|---|---|---|---|---|
| 2×2, 1 | 5 | 4 | 0.002 | 0.004 |
| 2×2, 2 | 7 | 8 | 0.001 | 0.015 |
| 4×4, 1 | 9 | 8 | 0.007 | 0.019 |
| 4×4, 2 | 11 | 16 | 0.005 | 0.038 |

These sizes fit current IBM devices that support dynamic circuits.

### 4.8 Scaling (E8, `e8_scaling.csv`)

| Image | Legacy 3n-qubit state | Recycled (1 hop) | Recycled (3 hops) | Time per copy (3 hops) |
|---|---|---|---|---|
| 16×16 | 256 MiB | 16 KiB | 256 KiB | 7 ms |
| 32×32 | 16 GiB | 64 KiB | 1 MiB | 33 ms |
| 64×64 | 1 TiB | 256 KiB | 4 MiB | 158 ms |

## 5. Limitations and future work

- **Single process.** The global state lives in one process, as in SimulaQron. Separation is enforced by the API and, in `qimtel.distributed`, by OS processes communicating over TCP.
- **No timing model.** Link generation is deterministic and has no timing; memory decoherence is a per-round dephasing probability. A NetSquid back-end would add realistic timing.
- **Mitigation scope.** Mitigation is derived for computational-basis read-out. Mitigating QHED under noise, which needs the Z component too, is open.
- **Future directions.** Entanglement purification before swapping, multiplexed parallel teleportation of the image qubits, and running the dynamic circuits on IBM hardware.

## 6. Reproducibility

```bash
pip install -r requirements.txt
python -m pytest -q                    # 28 tests
python experiments/run_all.py          # all tables and figures (~5 min)
python -m qimtel.distributed demo --image assets/diamond_16x16.png --side 8 --hops 3 --shots 300
```
