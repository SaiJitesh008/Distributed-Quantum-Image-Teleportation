# Two-laptop demo: 16 real images, and proof that no image data reaches Bob

## How to run it on two laptops (same Wi-Fi)

1. **Alice's laptop.** Clone the repo, then `pip install -r requirements.txt`, then `python app.py`. Find the laptop's IP address (for example `192.168.1.20`).
2. **Bob's laptop.** Open `http://192.168.1.20:5000` and click **BOB**.
3. **Alice's laptop.** Open `http://localhost:5000`, click **ALICE**, then pick an image from the gallery or press **TELEPORT WHOLE GALLERY (16)**.
4. **Optional.** A third device can open the page as **EVE** to watch the classical channel.

The gallery has 4 different real photographs at each size, auto-levelled and taken from scikit-image's public-domain and CC0 sample set (`gallery/manifest.json`, rebuild with `python experiments/make_gallery.py`):

| Size | Images | Qubits |
|---|---|---|
| 16x16 | cameraman, cat, horse, coffee | 8 |
| 8x8 | rocket, phantom, coins, moon | 6 |
| 4x4 | retina, clock, text, hubble | 4 |
| 2x2 | checkerboard, page, brick, grass | 2 |

## Where the qubits live, and what crosses the Wi-Fi

Two ordinary laptops have no quantum link, so *physical* teleportation between them is impossible. The qubits are emulated by the server on **Alice's laptop**, which plays the role of the quantum hardware.

Bob's laptop receives exactly three kinds of message. A server-side allow-list (`emit_to_bob` in `app.py`) refuses anything else:

| Event | Content | Carries image information? |
|---|---|---|
| `session` | grid size, number of hops, link fidelity, number of copies | No. Protocol settings only; no image name, brightness or pixels |
| `bob_batch` | per copy: the **raw detector read-out** of Bob's qubits, measured *before* correction, plus the **classical correction bits** | Neither stream alone carries any: each is uniformly random. Only their XOR (computed in Bob's browser) follows the image's statistics |
| `finished` | resource counters | No |

Bob *tracks* his Pauli corrections instead of applying them, a standard technique called Pauli-frame tracking. For a measurement in the computational basis, an X correction just flips the measured bit, so Bob's browser computes `outcome = detector_clicks XOR x_correction_bits`.

This is the teleportation principle made visible. The "quantum" stream alone gives noise (the **DETECTOR CLICKS ONLY** panel), the classical bits alone give noise (the **EVE** panel), and only the two together give the image. In a real network the detector read-out would be produced *inside* Bob's own quantum device. Here it travels over Wi-Fi from the emulated hardware, and that stream is the stand-in for the quantum channel.

Bob's browser then sends what it rebuilt back to Alice (Bob → Alice), and Alice's page scores it against her original.

## Test 1: two separate browsers over the network address

`experiments/two_browser_test.js` launches **two independent Chromium processes** (separate profiles; laptop 1 is Alice, laptop 2 is Bob). Both connect to the server over its network IP, not localhost, and every byte Bob's browser receives is recorded. The full 16-image gallery was run twice, with perfect links and with link fidelity 0.97 (2 nodes).

### What Bob's browser received (`experiments/results/two_browser_F1.json` and `two_browser_F097.json`)

| | Perfect links | F = 0.97 |
|---|---|---|
| HTTP paths requested by Bob | `/`, `style.css`, `socket.io.min.js`, `script.js`, `/socket.io/` | same |
| Gallery image requests by Bob | **0** | **0** |
| Socket.IO payloads received | 497 (694 KB) | 499 (694 KB) |
| Image names, `norm`, `image`, `pixels`, `amplitude`, Alice-only events | **0 occurrences** | **0 occurrences** |
| Non-integer numbers | 32 (the link fidelity and flip probability, twice per image) | 32 |
| Bob page's own wire-inspector checks | all 3 passed | all 3 passed |
| Time for all 16 images | 34 s | 35 s |

### What Bob rebuilt (PSNR in dB against Alice's original)

"Clicks only" means without correction bits. "CLI processes" is Test 2 below.

| Image | Size | Clicks only (F=1) | Browser, corrected (F=1) | CLI processes (F=1) | Clicks only (F=0.97) | Browser, corrected (F=0.97) | Browser, + inversion (F=0.97) | CLI processes (F=0.97) |
|---|---|---|---|---|---|---|---|---|
| cameraman | 16x16 | 10.54 | 21.55 | 21.06 | 10.22 | 20.49 | 19.92 | 20.31 |
| cat | 16x16 | 14.96 | 21.34 | 21.7 | 14.58 | 21.27 | 20.13 | 21.28 |
| horse | 16x16 | 7.44 | 22.5 | 20.87 | 7.65 | 18.04 | 19.46 | 17.8 |
| coffee | 16x16 | 11.71 | 23.78 | 23.29 | 11.58 | 22.91 | 22.04 | 23.0 |
| rocket | 8x8 | 13.43 | 28.03 | 27.12 | 13.5 | 28.47 | 27.57 | 28.48 |
| phantom | 8x8 | 10.16 | 27.51 | 26.91 | 10.05 | 22.24 | 24.55 | 22.05 |
| coins | 8x8 | 13.52 | 26.85 | 27.75 | 13.47 | 27.81 | 26.23 | 25.48 |
| moon | 8x8 | 14.65 | 25.82 | 25.42 | 15.4 | 24.25 | 23.71 | 24.25 |
| retina | 4x4 | 9.28 | 27.91 | 28.43 | 9.2 | 21.31 | 26.16 | 21.66 |
| clock | 4x4 | 9.97 | 27.25 | 27.87 | 9.83 | 25.04 | 27.39 | 23.83 |
| text | 4x4 | 10.86 | 29.9 | 30.05 | 10.58 | 28.98 | 27.8 | 26.35 |
| hubble | 4x4 | 11.42 | 33.47 | 35.72 | 11.41 | 28.65 | 31.91 | 28.89 |
| checkerboard | 2x2 | 6.78 | 27.89 | 27.8 | 6.52 | 18.19 | 26.85 | 20.0 |
| page | 2x2 | 9.26 | 33.16 | 30.59 | 9.28 | 26.97 | 31.06 | 28.73 |
| brick | 2x2 | 6.9 | 29.37 | 33.03 | 7.31 | 22.23 | 34.62 | 21.11 |
| grass | 2x2 | 6.72 | 31.4 | 30.62 | 7.01 | 25.53 | 24.53 | 27.81 |

![Bob's page](img/two_laptop_bob.png)

## Test 2: Alice and Bob as two separate command-line processes

`python experiments/gallery_benchmark.py` runs the same 16 images with Alice and Bob as separate OS processes over TCP (`qimtel.distributed`). The back-end also scans every byte it sends to each node:

- Amplitude uploads detected *from* Alice: one per copy (512 to 4,096). This is the positive control showing that the scanner does catch image data.
- Image-like messages detected *to* Bob: **0 in all 32 runs**.
- Bob's process received only qubit handles, correction bits and his own measurement results: 0.3 MB (2x2) to 8.8 MB (16x16).

![](../experiments/figures/gallery_two_node.png)

## What the numbers say

- **Bob recovers every image.** With perfect links, PSNR is 21–24 dB at 16x16 (4,096 copies), 25–28 dB at 8x8, 27–36 dB at 4x4 and 28–33 dB at 2x2. The browser and command-line runs agree within shot noise.
- **Without the correction bits, Bob gets noise** (6–15 dB). The image appears only when both streams are combined.
- **Noisy links cost quality:** about 0–5 dB here with one hop at F = 0.97 (`docs/network_benchmark.md` covers more hops).
- **Noise inversion is a trade-off at these copy counts.** It helped 8 of the 16 images. On the 2x2 and 4x4 images it often recovered several dB (checkerboard 18.2 → 26.9), and on most 8x8 and 16x16 images it cost about 1 dB because of shot-noise amplification. More copies fix this (see `docs/paper.md` §4.4).
- **PSNR is a noisy statistic for 2x2 images** (four pixels), so single runs at that size scatter by a few dB.

## Limits of the demo, stated plainly

- **Not physical teleportation.** The qubits are emulated on Alice's laptop, which is unavoidable without quantum hardware and a quantum link. Treat the server as the quantum hardware that both labs share.
- **Gallery images are public.** Bob's browser never fetches them (verified above), but anyone could. For a strictly blind test, have Alice upload her own image.
- **The server trusts the local network.** There is no authentication, so run it only on a network you control.

## Before vs after the classical key (all 16 images)

`python experiments/before_after_key.py` shows, for every gallery image, what Bob gets from his detector clicks alone (before the key) and after XOR-ing in the classical correction bits (after the key). Settings: 2 nodes, perfect links. Results are in `experiments/results/before_after_key.csv`.

Before the key, every one of the 2^n possible outcomes shows up and the picture is flat noise (PSNR 6–15 dB, SSIM about 0). After the key the image appears (PSNR 21–34 dB, SSIM 0.90–0.99 for 8x8 and 16x16).

![](../experiments/figures/before_after_key.png)
