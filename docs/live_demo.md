# Live demo evidence: two real laptops, 12 Dec 2026

These are the original, unedited screenshots (Alice's laptop) and phone photos (Bob's laptop) from the first live run on two physical laptops. Alice's laptop ran `python app.py`; Bob's laptop opened `http://10.108.54.34:5000` in a browser on the same network. The numbers are analysed in [real_two_laptop_run.md](real_two_laptop_run.md).

All runs use 16x16 images (8 qubits) with 4,096 copies each.

## Perfect links (F = 1)

| Setting | Alice's laptop | Bob's laptop |
|---|---|---|
| horse, 2 nodes | ![](img/live_demo/alice_01_horse_2nodes_F1.png) | ![](img/live_demo/bob_01_horse_2nodes_F1.jpeg) |
| coffee, 4 nodes | ![](img/live_demo/alice_02_coffee_4nodes_F1.png) | ![](img/live_demo/bob_02_coffee_4nodes_F1.jpeg) |
| coffee, 4 nodes, edge detection | ![](img/live_demo/alice_03_coffee_4nodes_F1_edges.png) | ![](img/live_demo/bob_03_coffee_4nodes_F1_edges.jpeg) |
| cat, 6 nodes | ![](img/live_demo/alice_09_cat_6nodes_F1.png) | ![](img/live_demo/bob_06_cat_6nodes_F1.jpeg) |
| cat, 6 nodes, edge detection | ![](img/live_demo/alice_10_cat_6nodes_F1_edges.png) | ![](img/live_demo/bob_08_cat_6nodes_F1_edges.jpeg) |

## Noisy links (F = 0.90, 6 nodes)

| What it shows | Screenshot |
|---|---|
| Alice's verification table mid-run | ![](img/live_demo/alice_04_6nodes_F090_table.png) |
| Old exact noise inversion collapsing to speckle (4.3 dB) | ![](img/live_demo/alice_05_6nodes_F090_old_inversion.png) |
| Bob during the run | ![](img/live_demo/bob_05_6nodes_F090.jpeg) |
| cat, rebuilt | ![](img/live_demo/alice_06_cat_6nodes_F090.png) |
| cat, edge detection selected | ![](img/live_demo/alice_07_cat_6nodes_F090_edges.png) |
| Edge-detection row stuck on "waiting" (bug, fixed since) | ![](img/live_demo/alice_08_cat_6nodes_F090_edges_waiting.png) |
| Bob's edge maps | ![](img/live_demo/bob_07_cat_6nodes_F090_edges.jpeg) |

## Bob's wire inspector

Every message that reached Bob's laptop during the run. All three checks pass: no pixels, no image names and no Alice-only messages.

![](img/live_demo/bob_04_wire_inspector.jpeg)

## After the fixes (two browsers, same settings)

The noise-adaptive mitigation that replaced the exact inverse, re-run at F = 0.90 over 6 nodes:

![](img/live_demo/after_fix_6nodes_F090_table.png)
