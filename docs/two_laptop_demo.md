# Two-laptop demo: 16 real images, and proof that no image data reaches Bob

## Step by step: running it on two real laptops

You need two laptops on the **same Wi-Fi** (a phone hotspot works well; some college and office networks block laptop-to-laptop traffic). Only Alice's laptop needs Python. Bob's laptop only needs a web browser.

### On Alice's laptop (runs the server)

1. Install **Python 3.10 or newer** from python.org. On Windows, tick "Add Python to PATH" during setup.
2. Open a terminal (Windows: PowerShell; Mac: Terminal) and run:
   ```bash
   git clone https://github.com/SaiJitesh008/Distributed-Quantum-Image-Teleportation.git
   cd Distributed-Quantum-Image-Teleportation
   git checkout claude/project-thread-nrhy25   # until the PR is merged
   python -m pip install -r requirements.txt
   python app.py
   ```
   On a Mac, use `python3` instead of `python` if `python` is not found.
3. The terminal prints the address, for example `http://192.168.1.20:5000`. If Windows asks whether Python may use the network, click **Allow** (tick "Private networks").
4. Open `http://localhost:5000` in a browser on Alice's laptop and click **ENTER AS ALICE**. The **§02 CONNECT BOB** box shows the exact address for Bob, with a Copy button.

### On Bob's laptop (browser only)

5. Type the address from step 4 into any browser, for example `http://192.168.1.20:5000`.
6. Click **ENTER AS BOB**. On Alice's screen, the **BOB** chip in the top bar turns green.

### Run the demo

7. On Alice's laptop, choose the settings in **§01 NETWORK**: repeaters (0 to 4, so 2 to 6 nodes) and link fidelity F (1.00 is a perfect link; 0.97 adds realistic noise).
8. Click **TELEPORT ALL 16**, or click one image and then **TELEPORT SELECTED**. You can also upload your own picture and pick its grid size.
9. Watch Bob's laptop. **BEFORE KEY** shows noise (his qubits measured without the correction bits); **AFTER KEY** shows the image appear as copies arrive.
10. Back on Alice's laptop, **§04 VERIFICATION** shows what Bob rebuilt next to the original, with PSNR scores (green 20 dB or more, amber 15 to 20, red below 15).
11. On Bob's laptop, **§02 WIRE INSPECTOR** lists every message his laptop received and shows three PASS checks: no pixels, no image names and no Alice-only messages reached it.
12. To abort, press **STOP** (red, next to TELEPORT ALL 16). It stops the whole run, including any queued images, tells Bob's screen "Stopped by Alice", and lets you change the settings or pick another image and start again. Only one run can be active at a time.
13. **← CHANGE ROLE** (top right) takes any laptop back to the role picker. If Alice leaves in the middle of a run, the run is stopped.
14. Optional: a third device can open the same address and click **ENTER AS EVE** to see that the intercepted correction bits are about 50% ones, pure coin flips.

### If Bob's laptop cannot connect

- Check both laptops are on the same network, and try a phone hotspot.
- Windows: allow Python through the firewall (Windows Security, Firewall, "Allow an app through firewall").
- Port 5000 busy (common on Macs, AirPlay uses it): run `QIMTEL_PORT=5077 python app.py` (PowerShell: `$env:QIMTEL_PORT=5077; python app.py`) and use `:5077` in the address.

The gallery has 4 different real photographs at each size, auto-levelled and taken from scikit-image's public-domain and CC0 sample set (`gallery/manifest.json`, rebuild with `python experiments/make_gallery.py`):

| Size | Images | Qubits |
|---|---|---|
| 16x16 | cameraman, cat, horse, coffee | 8 |
| 8x8 | rocket, phantom, coins, moon | 6 |
| 4x4 | retina, clock, text, hubble | 4 |
| 2x2 | checkerboard, page, brick, grass | 2 |

## Where the qubits live, and what crosses the Wi-Fi

Two ordinary laptops have no quantum link, so *physical* teleportation between them is impossible. The qubits are emulated by the server on **Alice's laptop**, which plays the role of the quantum hardware.

Bob's laptop receives only protocol messages (plus `presence`, the online indicators). A server-side allow-list (`emit_to_bob` in `app.py`) refuses anything else:

| Event | Content | Carries image information? |
|---|---|---|
| `session` | grid size, number of hops, link fidelity, number of copies | No. Protocol settings only; no image name, brightness or pixels |
| `bob_batch` | per copy: the **raw detector read-out** of Bob's qubits, measured *before* correction, plus the **classical correction bits** | Neither stream alone carries any: each is uniformly random. Only their XOR (computed in Bob's browser) follows the image's statistics |
| `finished` | resource counters | No |
| `stopped` | session id and the number of copies sent before Alice pressed STOP | No |

Bob *tracks* his Pauli corrections instead of applying them, a standard technique called Pauli-frame tracking. For a measurement in the computational basis, an X correction just flips the measured bit, so Bob's browser computes `outcome = detector_clicks XOR x_correction_bits`.

This is the teleportation principle made visible. The "quantum" stream alone gives noise (the **DETECTOR CLICKS ONLY** panel), the classical bits alone give noise (the **EVE** panel), and only the two together give the image. In a real network the detector read-out would be produced *inside* Bob's own quantum device. Here it travels over Wi-Fi from the emulated hardware, and that stream is the stand-in for the quantum channel.

Bob's browser then sends what it rebuilt back to Alice (Bob → Alice), and Alice's page scores it against her original.

## Eve's attempt (third device)

Eve's screen now tries to rebuild the image. For every copy she receives the **same correction-bit string Bob gets** (`classical_bits.msgs`), but none of Bob's detector clicks. She applies Bob's frame arithmetic, taking the XOR of each qubit's x-bits over the hops, and treats the resulting pattern as the pixel address. When the image finishes she sends her guess to the server, and Alice's verification table scores it in an **Eve's attempt** column next to Bob's.

Three-browser test (all 16 images, 3 nodes, F = 1; `tests/test_webapp.py::test_eve_gets_bits_only_and_her_guess_is_noise`):

| | Bob (clicks XOR bits) | Eve (bits only) |
|---|---|---|
| PSNR | 21.1 to 34.0 dB | 6.5 to 15.6 dB, the same as Bob's clicks-only column |
| SSIM (8x8 and 16x16) | 0.88 to 0.98 | −0.06 to 0.12 |

Eve's histogram is flat because the correction bits are uniformly random and independent of the image. A flat grey guess scores about 15 dB on low-contrast images such as moon and cat, which is why SSIM is the clearer measure. Eve's browser received no image names, pixels, brightness values or detector clicks.

## Test 1: two separate browsers over the network address

`experiments/two_browser_test.js` launches **two independent Chromium processes** (separate profiles; laptop 1 is Alice, laptop 2 is Bob). Both connect to the server over its network IP, not localhost, and every byte Bob's browser receives is recorded. The full 16-image gallery was run twice, with perfect links and with link fidelity 0.97 (2 nodes).

### What Bob's browser received (`experiments/results/two_browser_F1.json` and `two_browser_F097.json`)

| | Perfect links | F = 0.97 |
|---|---|---|
| HTTP paths requested by Bob | `/`, `style.css`, `socket.io.min.js`, `script.js`, `/socket.io/` (the redesigned UI also loads 5 font files) | same |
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

### Re-run after the UI redesign (3 nodes, F = 0.97)

The redesigned site was re-tested the same way with one repeater (3 nodes) and F = 0.97 (`experiments/results/two_browser_F097_2hop.json`). Bob's browser requested only the page, the stylesheet, the two scripts, 5 font files and `/socket.io/`, received 499 payloads with 0 forbidden words, and all 3 wire checks passed. All 16 images took 67 s. Bob's corrected images scored 16.0 to 27.2 dB (clicks only: 5.9 to 15.1 dB).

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
