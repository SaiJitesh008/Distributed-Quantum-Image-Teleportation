# Running the network on several real devices

Every node (Alice, the repeaters R1..R4, Bob) is a separate program that talks over TCP, so they can run on different laptops or Raspberry Pis on the same Wi-Fi or LAN. One machine also runs the **quantum back-end**: the simulator that plays the role of the physical qubits and fibre links.

```
 laptop 1            laptop 2        laptop 3        laptop 4        laptop 5        laptop 6
 ALICE  ── EPR ──►   R1   ── EPR ──► R2  ── EPR ──►  R3  ── EPR ──►  R4  ── EPR ──►  BOB
   │ classical bits    │               │               │               │               ▲
   └───────────────────┴───────────────┴───────────────┴───────────────┴───────────────┘
                 all quantum operations go to the back-end on laptop 1 (port 7000)
```

## What is real and what is simulated

| Part | Status |
|---|---|
| Separate devices and processes, each running its own protocol logic | Real |
| Classical channel: correction bits, swap outcomes, acknowledgements over the network | Real |
| Ownership: a node can only operate on qubits it holds | Enforced by the back-end |
| Qubits, entanglement, Bell measurements | Simulated on the back-end machine |

Physical teleportation between devices needs a quantum link, such as entangled photons over fibre, which ordinary computers do not have. The setup below is the standard way to emulate a quantum network: SimulaQron and QuNetSim use the same split.

## Steps (6 devices, 16x16 image, link fidelity 0.97)

On every device:

```bash
git clone https://github.com/SaiJitesh008/Distributed-Quantum-Image-Teleportation
cd Distributed-Quantum-Image-Teleportation && pip install -r requirements.txt
```

On the back-end device (for example, IP 192.168.1.10):

```bash
python -m qimtel.distributed server --hops 5 --fidelity 0.97 --bind 0.0.0.0 --port 7000
```

On each node device, start Bob first and Alice last:

```bash
python -m qimtel.distributed node Bob   --hops 5 --side 16 --shots 4096 --server 192.168.1.10 --out bob.json
python -m qimtel.distributed node R4    --hops 5 --side 16 --shots 4096 --server 192.168.1.10
python -m qimtel.distributed node R3    --hops 5 --side 16 --shots 4096 --server 192.168.1.10
python -m qimtel.distributed node R2    --hops 5 --side 16 --shots 4096 --server 192.168.1.10
python -m qimtel.distributed node R1    --hops 5 --side 16 --shots 4096 --server 192.168.1.10
python -m qimtel.distributed node Alice --hops 5 --side 16 --shots 4096 --server 192.168.1.10 --image assets/input_image.png
```

`bob.json` then contains Bob's reconstructed image, his measurement counts, the timings and the per-node network traffic. Use `--hops 1` with only Alice and Bob for the two-device version.

Firewall: allow inbound TCP 7000 on the back-end device. The back-end has no authentication, so run it only on a network you trust.
