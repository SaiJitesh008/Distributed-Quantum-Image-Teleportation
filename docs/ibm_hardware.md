# Running the teleportation on real IBM Quantum hardware

`experiments/ibm_hardware_run.py` builds the same teleportation circuit as the simulator (`qimtel.qiskit_circuits`). It uses mid-circuit Bell measurements, classical feed-forward (`if_test`) and qubit reset, which IBM devices support as *dynamic circuits*. By default it teleports the eight 2x2 and 4x4 gallery images over one hop. Each 2x2 circuit uses 5 qubits and each 4x4 circuit uses 9. With `--hops 2`, adding one repeater, they use 7 and 11 qubits.

## Steps

```bash
python -m pip install -r requirements-ibm.txt
python experiments/ibm_hardware_run.py --fake                 # rehearsal: noisy simulator of an IBM device, no account
python experiments/ibm_hardware_run.py --save-token API_KEY   # once; the key is stored in ~/.qiskit, never in the repo
python experiments/ibm_hardware_run.py                        # least-busy device, 4096 shots, 8 images
python experiments/ibm_hardware_run.py --job-id JOB_ID        # re-download results if the window was closed
```

Results are written to `experiments/results/ibm/ibm_<date>.csv`/`.json` and `experiments/figures/ibm_<date>.png`. For each image the script reports:

- **PSNR (ideal simulation vs hardware):** how close Bob's rebuilt image is to the original.
- **Classical fidelity:** the overlap between the hardware histogram and the ideal |amplitude|^2.
- **Effective bit-flip q:** the per-qubit flip probability that best explains the hardware histogram. It plays the same role as the link noise q in the simulator's model, so the hardware can be placed on the simulator's fidelity curves.

## Rehearsal on the noisy simulator (fake_torino, 2048 shots, 1 hop)

These numbers come from a simulator, not hardware. They show roughly what to expect:

| Size | Ideal sim | Fake IBM | Effective q |
|---|---|---|---|
| 2x2 (4 images) | 33-40 dB | 14.8-23.7 dB | 0.03-0.06 |
| 4x4 (4 images) | 30-36 dB | 15.5-20.6 dB | 0.07-0.10 |

The 4x4 circuits transpile to a depth of about 160, against about 35 for 2x2, so they accumulate more error.

## Budget

The IBM Open Plan gives a limited amount of free device time each month. The default run is one job of 8 circuits × 4,096 shots, and it fits comfortably. Queue times can be long, so keep the job id; `--job-id` fetches the results later.
