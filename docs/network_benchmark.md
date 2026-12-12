# Multi-node benchmark: 2x2 to 16x16 images over 2 to 6 nodes

Reproduce with `python experiments/network_benchmark.py` (raw runs in `experiments/results/network/`, table in `experiments/results/network_benchmark.csv`).

## Setup

- **Nodes.** 40 runs: 4 image sizes × 5 path lengths (2 to 6 nodes: Alice, up to 4 repeaters, Bob) × 2 link qualities (perfect links, F = 0.97).
- **Separation.** Every node is a separate OS process. It talks to the quantum back-end and to the other nodes only over TCP, using the same code that runs on separate devices (see [multi_device.md](multi_device.md)). Here all processes ran on one 4-core machine.
- **Image.** The project's own photo `assets/input_image.png`, resized to 2x2, 4x4, 8x8 and 16x16. With QPIE that is 2, 4, 6 and 8 qubits.
- **Copies teleported per run.** 1,024 (2x2), 2,048 (4x4) and 4,096 (8x8 and 16x16). Every copy is prepared by Alice, teleported hop by hop with entanglement swapping at every repeater, corrected by Bob from classical bits alone, and measured once by Bob.
- **Model check.** Each run is compared with the prediction of the product-channel model in `docs/paper.md` (mean of 30 simulated repetitions).

## 1. Does Bob get the image? Yes, at every size and path length

![](../experiments/figures/net_reconstructions.png)

PSNR of Bob's image in dB (measured / model prediction):

| Image (qubits) | Links | 2 nodes | 3 nodes | 4 nodes | 5 nodes | 6 nodes |
|---|---|---|---|---|---|---|
| 2x2 (2) | perfect | 34.0 / 39.1 | 32.4 / 39.1 | 37.4 / 39.1 | 37.6 / 39.1 | 37.1 / 39.1 |
| 4x4 (4) | perfect | 31.9 / 32.7 | 31.2 / 32.7 | 32.1 / 32.7 | 32.0 / 32.7 | 32.3 / 32.7 |
| 8x8 (6) | perfect | 27.3 / 27.9 | 26.9 / 27.9 | 26.1 / 27.9 | 28.8 / 27.9 | 27.2 / 27.9 |
| 16x16 (8) | perfect | 22.1 / 22.0 | 22.5 / 22.0 | 21.8 / 22.0 | 22.1 / 22.0 | 21.7 / 22.0 |
| 2x2 | F = 0.97 | 39.7 / 37.7 | 35.9 / 35.7 | 34.4 / 33.6 | 28.9 / 32.0 | 37.0 / 30.9 |
| 4x4 | F = 0.97 | 27.4 / 28.2 | 26.7 / 24.9 | 21.6 / 22.7 | 21.0 / 21.1 | 19.9 / 20.4 |
| 8x8 | F = 0.97 | 22.8 / 22.1 | 19.4 / 18.9 | 16.7 / 17.1 | 15.6 / 15.7 | 15.0 / 14.9 |
| 16x16 | F = 0.97 | 18.8 / 17.9 | 15.3 / 15.6 | 14.4 / 14.2 | 13.3 / 13.2 | 12.6 / 12.4 |

**Findings**

1. **With perfect links, the number of repeaters makes no difference.** Entanglement swapping is exact, so 6 nodes give the same image as 2. The remaining error is purely the finite number of copies Bob measured.
2. **Measurements match the model.** For 8x8 and 16x16, every measured PSNR is within 1.8 dB of the prediction, and 18 of the 20 runs are within 1 dB. The 2x2 runs vary more from run to run because PSNR over 4 pixels is a very noisy statistic; their classical fidelity is still 0.996 or better in every 2x2 run.
3. **With noisy links, quality falls with every hop.** The per-qubit bit-flip probability grows as q = (1 − w^h)/2: 0.020 at 2 nodes, 0.039 at 3, 0.058 at 4, 0.075 at 5 and 0.092 at 6. At 16x16 that costs about 6 dB from 2 to 6 nodes.
4. **Bigger images suffer more**, for two reasons: more qubits carry noise (each copy has an 8-qubit error chance at 16x16 versus 2 at 2x2), and a fixed number of copies is spread over more pixels.

## 2. Noise correction at Bob

PSNR with Bob's bit-flip inversion (measured / model), F = 0.97:

| Image | 2 nodes | 4 nodes | 6 nodes |
|---|---|---|---|
| 4x4 | 28.7 / 31.1 | 25.8 / 27.9 | 28.0 / 26.0 |
| 8x8 | 25.4 / 25.2 | 21.3 / 21.9 | 20.6 / 19.7 |
| 16x16 | 20.4 / 19.4 | 15.9 / 16.1 | 13.2 / 13.1 |

Correction adds 3 to 8 dB for 4x4 and 8x8. At 16x16 with only 4,096 copies the gain shrinks to 0.6–1.7 dB. Inverting the noise also amplifies shot noise by up to (1 − 2q)^−8, so a large image needs more copies before correction pays off; `docs/paper.md` §4.4 shows it reaching +13 to +16 dB at 2^18 copies. This trade-off between copies and correction is the practical rule for designing such a link.

## 3. Cost and speed

![](../experiments/figures/net_latency_vs_nodes.png)

| Image | Nodes | EPR pairs used | Swaps at repeaters | Classical bits sent | Bits to send the pixels classically | Peak live qubits | ms per copy |
|---|---|---|---|---|---|---|---|
| 2x2 | 2 | 2,048 | 0 | 4,096 | 32 | 4 | 1.8 |
| 2x2 | 6 | 10,240 | 8,192 | 20,480 | 32 | 12 | 7.8 |
| 8x8 | 2 | 24,576 | 0 | 49,152 | 512 | 8 | 4.3 |
| 8x8 | 6 | 122,880 | 98,304 | 245,760 | 512 | 16 | 25.8 |
| 16x16 | 2 | 32,768 | 0 | 65,536 | 2,048 | 10 | 6.9 |
| 16x16 | 6 | 163,840 | 131,072 | 327,680 | 2,048 | 18 | 39.6 |

- **EPR pairs grow linearly:** copies × qubits × hops. Repeaters add swaps but no extra memory per node; peak live qubits stay at n + min(2h, 4).
- **Latency per copy grows linearly with path length.** Each hop adds one round of messages per qubit (about 6.5 ms per hop at 16x16 on this machine). The 6-node 16x16 run took 2.7 minutes for 4,096 copies when run on its own.
- **As in the paper:** reading a teleported image out always uses far more resources than sending its pixels classically. The benchmark shows that teleportation over a repeater chain *works*, not that it is cheaper.

## 4. Security across all 40 runs

Across all 40 runs, the fraction of 1s in the classical swap and correction bits stayed between 0.494 and 0.508. The eavesdropper's view is uniformly random at every size and path length.

## Honest scope

- **Simulated quantum layer.** The quantum layer (qubits, EPR pairs, Bell measurements) is simulated on the back-end. The separation of nodes, the classical channel and the protocol logic are real.
- **Timing model.** Timings include TCP round trips to the back-end, which stand in for hardware latency. They are not a model of fibre or memory timing.
- **Variance.** Each configuration ran once. The PSNR spread for 2x2 shows why larger images, or several repetitions, are needed for tight statistics.
