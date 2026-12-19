# Real two-laptop run (12 Dec 2026)

The web demo was run on **two physical laptops** on the same network. Alice's laptop ran `python app.py`; Bob's laptop opened `http://10.108.54.34:5000` in a browser (Brave). All 18 original screenshots and photos from the run are in [live_demo.md](live_demo.md). This page reports what they show, what went wrong, and what was changed. The qubits are still emulated on Alice's laptop (see [two_laptop_demo.md](two_laptop_demo.md)); what is real here is the separation: two machines, and Bob's machine only ever receives detector clicks and correction bits.

## Results

All 16x16 images, 4,096 copies each. PSNR in dB against Alice's original, with SSIM in brackets. "Before key" means Bob's detector clicks without the correction bits; "After key" means clicks XOR correction bits.

| Image | Nodes | Link F | Before key | After key | Noise inversion (old) | Bob's stats |
|---|---|---|---|---|---|---|
| horse | 2 | 1.00 | 7.46 (−0.028) | **21.49 (0.974)** | n/a | 32,768 EPR pairs; 0.498 ones; 256/256 raw outcomes |
| coffee | 4 | 1.00 | 11.64 (0.002) | **24.34 (0.946)** | n/a | 98,304 EPR pairs; 0.501 ones; 256/256 |
| cat | 6 | 1.00 | 15.11 (0.032) | **21.46 (0.894)** | n/a | 163,840 EPR pairs; 0.500 ones; 256/256 |
| cameraman | 6 | 0.90 | 10.44 (0.045) | 12.39 (0.308) | 4.33 (0.058) | q = 0.256 |
| cat | 6 | 0.90 | 14.86 (0.077) | 15.90 (0.234) | 4.38 (0.015) | 163,840 EPR pairs; 0.500 ones |

Quantum edge detection (QHED) was also run on coffee (4 nodes, F = 1) and cat (6 nodes, F = 1 and 0.90). Bob's screens showed the horizontal and vertical edge maps, but Alice's table stayed on "waiting" (bug 2 below).

**What it confirms**

1. **Perfect links work at every chain length.** At F = 1, Bob's corrected image scores 21 to 24 dB, with SSIM 0.89 to 0.97, for 2, 4 and 6 nodes. Without the key it scores 7 to 15 dB, with SSIM near 0. That matches the simulator's prediction for 4,096 copies of a 16x16 image (22.2 dB on average) and shows that the repeaters add no error when links are perfect.
2. **No image information reached Bob's laptop.** Every Bob screenshot shows all three wire-inspector checks as PASS. Bob received only `joined`, `presence`, `session`, `bob_batch` and `finished`. For example, after 4 images he had received 257 batches and 756,888 bytes.
3. **The correction bits are a one-time pad.** The fraction of ones was 0.498 to 0.501 in every run, and Bob's raw clicks covered all 256 outcomes, which looks uniform.
4. **Resource counts are exact.** EPR pairs = copies × qubits × links: 4,096 × 8 × {1, 3, 5} = 32,768, 98,304 and 163,840, as displayed.
5. **Low fidelity behaves as the model predicts.** At F = 0.90 over 5 links, each qubit flips with q = (1 − w⁵)/2 = 0.256, with w = (4F − 1)/3. Bob's corrected images are only slightly better than noise (12.4 and 15.9 dB). The model's average for this setting is 12.7 dB.

![Bob, horse, 2 nodes, F = 1](img/live_demo/bob_01_horse_2nodes_F1.jpeg)
![Bob's wire inspector](img/live_demo/bob_04_wire_inspector.jpeg)
![Alice, 6 nodes, F = 0.90: the old noise inversion collapses to speckle](img/live_demo/alice_05_6nodes_F090_old_inversion.png)

## What went wrong, and the fixes

### 1. Noise inversion collapsed at F = 0.90 over 6 nodes (4.3 dB)

**Cause.** The exact inverse of n bit-flip channels multiplies shot noise by A = (1 − 2q)⁻ⁿ. For q = 0.256 and n = 8 that is about **310×**. With 4,096 copies spread over 256 outcomes, the inverse is mostly amplified noise. Projecting it back onto the probability simplex leaves the black-and-white speckle seen on the screen. The lemma-based simulation predicts **4.7 dB** for this setting; the laptops showed 4.33 and 4.38 dB.

**Fix: noise-adaptive mitigation** (`qimtel.analytics.mitigate_bitflip`, the same rule in `static/script.js`). The rule uses only n, q and the number of copies, never the original image:

- If the predicted noise-to-signal ratio of the inverse, A·√(2ⁿ/copies), is at most 0.5, use the exact inverse. This is still the best choice for small images and mild noise.
- Otherwise, use **iterative Bayesian unfolding** (Richardson–Lucy), stopped by the **discrepancy principle**: stop once the model explains Bob's counts to within χ² ≤ 2ⁿ. It always stays a valid probability distribution and cannot blow up.

Bob's panel now names the method used, for example "IBU, 5 iterations".

The two methods were compared on all 16 gallery images with 5 repeats each (`experiments/mitigation_low_fidelity.py`, results in `experiments/results/mitigation_low_fidelity.csv`). Mean PSNR in dB:

| Setting | Size | Corrected | Exact inverse (old) | Adaptive (new) |
|---|---|---|---|---|
| F 0.97, 2 nodes | 2x2 | 23.8 | 30.5 | 30.5 (exact) |
| F 0.97, 2 nodes | 16x16 | 20.7 | 20.3 | 20.3 (exact) |
| F 0.95, 4 nodes | 16x16 | 16.3 | 13.6 | **16.7** (IBU) |
| F 0.90, 4 nodes | 8x8 | 16.8 | 13.0 | **18.2** (IBU) |
| F 0.90, 6 nodes | 2x2 | 10.4 | 22.5 | **22.5** (exact) |
| F 0.90, 6 nodes | 8x8 | 15.4 | 7.9 | **16.8** (IBU) |
| F 0.90, 6 nodes | 16x16 | 12.7 | **4.7** | **13.4** (IBU) |

The adaptive rule is never more than about 0.5 dB below the plain corrected image (worst case: 16x16 at F 0.97 over 3 nodes, 18.8 vs 19.3 dB). In every setting where the old inverse collapsed, it is the best of the three methods.

The fix was re-run in two browsers with the same settings (F = 0.90, 6 nodes). Mitigation now *improves* Bob's image instead of destroying it:

| Image | Before key | After key | Mitigation (new) |
|---|---|---|---|
| cameraman 16x16 | 10.73 | 12.48 | **13.66** |
| cat 16x16 | 14.71 | 16.03 | **16.73** |
| coins 8x8 | 12.90 | 16.27 | **17.79** (SSIM 0.56 → 0.73) |
| clock 4x4 | 11.00 | 12.39 | **15.33** |

![Re-test after the fix](img/live_demo/after_fix_6nodes_F090_table.png)

### 2. Edge-detection runs stayed on "waiting", which looked like duplicate rows

The duplicated "coffee" and "cat" rows were separate runs: one to rebuild the image and one for QHED. Only the rebuild runs ever sent a result back to Alice.

**Fix.** Bob now sends his two edge maps back, as P(ancilla = 1, pixel). Alice converts them to gradient magnitudes and correlates them with the exact classical gradient of her original. Each row is also labelled with its settings (size, nodes, F, task, copies), so repeated images are easy to tell apart.

**Honest finding.** QHED is much more sensitive to noise than rebuilding the image. Pearson correlation between Bob's edges and the exact edges, 4,096 copies (`qimtel.qhed`, fast mode):

| Image | F 1.0, any chain | F 0.97, 2 nodes | F 0.90, 6 nodes |
|---|---|---|---|
| phantom 8x8 | 0.94 / 0.91 | 0.84 / 0.78 | ≈ 0 |
| horse 16x16 | 0.70 / 0.83 | 0.41 / 0.53 | ≈ 0 |
| coffee 16x16 | 0.70 / 0.74 | 0.44 / 0.55 | ≈ 0 |
| cat 16x16 | 0.51 / 0.53 | 0.27 / 0.18 | ≈ 0 |

The reason is that a bit flip moves probability to a far-away pixel, which then shows up as a false edge everywhere. The browser re-test gave r = −0.02 and 0.07 for cat at F = 0.90 over 6 nodes. Distributed QHED therefore needs near-perfect links or entanglement purification.

### 3. Bob's laptop briefly dropped off and Alice's row never finished

In one screenshot the BOB chip is grey in the middle of a run. A laptop going to sleep or a browser throttling a background tab will do this. Bob then missed that image's `session` message and ignored the rest of its copies.

**Fix.** When Bob reconnects mid-image, the server re-sends the current session (`_live_bob_session`), and Bob rebuilds from the copies that are still to come. Alice also gets a warning if she starts an image while Bob is offline. This is covered by a test, and the browser re-test reloaded Bob's page in the middle of an image.

### 4. Two "Bob" addresses

`172.22.80.1` belongs to the Windows WSL / Hyper-V virtual adapter, which Bob cannot reach. The address that carries the default route (`10.108.54.34`) was already listed first. The others are now folded under "Other network adapters, only if the address above fails".

### 5. Six-node runs were slow (about 10 minutes per 16x16 image)

The simulator created every link of the chain before swapping, so a 6-node chain held n + 2h = 18 qubits: 786 ms per copy here. It now swaps each link as soon as the next one exists. The physics and the classical messages are identical, and the existing equivalence tests still pass. At most two links are alive at a time, so the peak is n + min(2h, 4) = 12 qubits: **8.9 ms per copy, 88× faster**. A 6-node 16x16 image now takes well under a minute.

## Reproduce

```bash
python -m pytest -q                                   # includes tests/test_mitigation.py and the new web tests
python experiments/mitigation_low_fidelity.py         # the mitigation table above
```
