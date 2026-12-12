# Distributed Quantum Image Teleportation

A faithful, node-separated simulation of **teleporting quantum images through an entanglement-swapping repeater chain**. It includes an exact noise model, channel-inversion error mitigation, receiver-side quantum edge detection, hardware-ready Qiskit dynamic circuits, a multi-process network mode and a three-role web demo (Alice, Bob, Eve).

> Research write-up with every result: **[docs/paper.md](docs/paper.md)**
> Multi-node benchmark (2x2 to 16x16 images over 2 to 6 node processes): **[docs/network_benchmark.md](docs/network_benchmark.md)**
> Running the nodes on separate real devices: **[docs/multi_device.md](docs/multi_device.md)**
> **Real run on two physical laptops** (results, the low-fidelity failure and its fix): **[docs/real_two_laptop_run.md](docs/real_two_laptop_run.md)**, with all original screenshots in **[docs/live_demo.md](docs/live_demo.md)**
> Two-laptop web demo with 16 real test images, and the audit that no image data reaches Bob: **[docs/two_laptop_demo.md](docs/two_laptop_demo.md)**

![QIMTEL landing page](docs/img/landing.png)

### Two-laptop demo in 60 seconds

On Alice's laptop (Python 3.10+):

```bash
git clone https://github.com/SaiJitesh008/Distributed-Quantum-Image-Teleportation.git
cd Distributed-Quantum-Image-Teleportation
python -m pip install -r requirements.txt
python app.py          # prints the address Bob should open
```

On Bob's laptop (same Wi-Fi), open the printed `http://<alice-ip>:5000` address and click **ENTER AS BOB**. On Alice's laptop, open `http://localhost:5000`, click **ENTER AS ALICE**, then **TELEPORT ALL 16**. Full steps and troubleshooting: [docs/two_laptop_demo.md](docs/two_laptop_demo.md).

| Alice: 16-image test gallery and verification of what Bob rebuilt | Bob: detector clicks only (noise), corrected image, wire inspector | Eve sees only uniformly random bits |
|---|---|---|
| ![](docs/img/two_laptop_alice.png) | ![](docs/img/two_laptop_bob.png) | ![](docs/img/eve.png) |

## Is this real quantum teleportation?

Yes. The simulator enforces the physical rules:
- Every qubit belongs to one node, and a node can only gate or measure its own qubits.
- Qubits move only as halves of EPR pairs sent to a *neighbouring* node.
- The image qubits themselves never travel. They are destroyed at Alice by her Bell measurements and recreated at Bob by Pauli corrections chosen from classical bits.
- Repeaters run real **entanglement swapping**: Bell-state measurements whose outcomes Bob folds into his correction.
- **Bob never sees amplitudes.** Like a real receiver, he learns the image only by measuring teleported copies, one outcome per copy.

Tests check fidelity 1.0 for random entangled registers over 1–4 hops, ownership violations, and agreement between the full protocol and the analytic model (`tests/`).

### What changed from v0 (the original course project)

The original circuit did correctly teleport the image qubits, but an audit found four problems:

| v0 claim | Finding | v1 |
|---|---|---|
| Double EPR pairs and entanglement swapping | `create_swapped_bridge()` was never called | Swapping runs over an h-hop chain (`qimtel/network.py`) |
| Distributed sender and receiver | The server sent Bob's full state vector over a WebSocket, which is not physically possible | Only classical bits cross between nodes; Bob measures |
| "Blind receiver" security | The scrambled image is the image with pixel indices XOR-permuted. We recover it with no key (`qimtel/security.py`) | The classical channel is a verified one-time pad (uniform, image-independent bits) |
| 24 qubits needed for 16×16 | Measured qubits can be discarded | n + min(2h, 4) live qubits (recycling plus eager swapping) |

The v0 code is kept in [`legacy/`](legacy/) for reference.

## Research contributions

1. **Product-channel lemma.** Teleporting an n-qubit image over h hops with Pauli noise acts as Λ^{⊗n}. With Werner links Λ is depolarising with parameter w^h, which gives exact image fidelity in closed form, checked against trajectories.
2. **Channel-inversion mitigation.** Bob's read-out is the ideal distribution passed through n bit-flip channels, which can be inverted exactly. QPIE PSNR rises from **19.9 to 32.8 dB** (1 hop, F = 0.97).
3. **Honest resource accounting.** Reading an image out always costs more EPR pairs than sending its pixels classically. NEQR becomes exact at about 4k copies, while QPIE needs about 32k copies for 30 dB.
4. **Distributed quantum image processing.** Bob runs QHED edge detection on the received state without ever reconstructing the image. The edge-map correlation reaches 0.99.
5. **Hardware path.** Qiskit dynamic circuits with feed-forward and reset (2n + 2h − 1 qubits), validated on Aer with and without noise.

## Quick start

```bash
pip install -r requirements.txt

# web demo: run on Alice's laptop, open http://<alice-ip>:5000 on Bob's laptop
python app.py                         # choose ALICE / BOB / EVE; Alice has a 16-image test gallery

# real multi-process network: Alice, repeaters and Bob are separate OS processes over TCP
python -m qimtel.distributed demo --image assets/diamond_16x16.png --side 8 --hops 3 --shots 300

# 40-run benchmark: 2x2..16x16 images over 2..6 node processes
python experiments/network_benchmark.py

# tests and all paper experiments
python -m pytest -q
python experiments/run_all.py         # writes experiments/results and experiments/figures
```

### Docker

```bash
docker build -t qimtel .
docker run -p 5000:5000 qimtel
```

The container runs the Flask-SocketIO server on port 5000. Any container host (Render, Fly.io, Railway, a VM) can run it unchanged.

### Library use

```python
import numpy as np
from qimtel import encode_qpie, NoiseModel, teleport_and_measure, psnr

img = np.random.randint(0, 256, (16, 16)).astype(float)
res = teleport_and_measure(encode_qpie(img), shots=2**15, hops=2,
                           noise=NoiseModel(link_fidelity=0.97), mitigate=True)
print(psnr(img, res.image), psnr(img, res.image_mitigated))
```

## Repository layout

```
qimtel/
  statevector.py      labelled-qubit simulator with measure-and-discard (qubit recycling)
  network.py          ownership-enforcing network, EPR distribution, swapping, teleportation
  noise.py            Werner links, gate depolarising, measurement and memory errors
  encodings.py        QPIE, FRQI, NEQR encoders and shot-based decoders
  analytics.py        product-channel model, exact fidelity, bit-flip inversion
  readout.py          faithful and fast teleport-and-measure pipelines, PSNR and SSIM
  qhed.py             quantum Hadamard edge detection at the receiver
  security.py         legacy key-less attack, classical-channel statistics
  qiskit_circuits.py  dynamic circuits for IBM hardware and Aer
  distributed.py      TCP quantum back-end and per-node processes
app.py, templates/, static/   web demo (Alice / Bob / Eve)
experiments/run_all.py        reproduces every table and figure in docs/paper.md
tests/                        28 tests
legacy/                       original v0 implementation
```

## References

- Yao et al., *Quantum Image Processing and Its Application to Edge Detection*, PRX 7, 031041 (2017). QPIE and QHED.
- Le, Dong & Hirota, *A flexible representation of quantum images*, QIP 10, 63 (2011). FRQI.
- Zhang et al., *NEQR: a novel enhanced quantum representation of digital images*, QIP 12, 2833 (2013).
- Hermans et al., *Qubit teleportation between non-neighbouring nodes in a quantum network*, Nature 605, 663 (2022).
- Main et al., *Distributed quantum computing across an optical network link*, Nature 638 (2025).
- Qiu, Guo & Chen, *Quantum teleportation of high-dimensional spatial modes: towards an image teleporter*, arXiv:2112.03764.
- Coopmans et al., *NetSquid*, arXiv:2010.12535; Wu et al., *SeQUeNCe*, arXiv:2009.12000; Diadamo et al., *QuNetSim*, arXiv:2003.06397.

## License

MIT, see [LICENSE](LICENSE).
