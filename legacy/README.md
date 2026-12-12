# v0: the initial version of the project

This folder keeps the original course-project code exactly as it was first written, so the initial and the updated versions can be compared side by side.

| File | What it did |
|---|---|
| `quantum_engine.py` | Built the QPIE state and a teleportation circuit with two EPR pairs per image qubit |
| `app.py`, `templates/`, `static/` | The original web app: the server sent Bob the full state vector over a WebSocket |
| `sender.py`, `receiver.py` | Command-line sender and receiver over a TCP socket |
| `draw_circuit.py` | Drew the circuit diagrams (`circuit_2x2.png`, `circuit_8x8.png`, `quantum_circuit_diagram.png`) |
| `config.py`, `2x2_Implementation/`, `8x8_Implementation/` | Image size settings |
| `quantum_bridge_result.png` | Result screenshot of v0 |

What the audit found, and how v1 (`qimtel/`, `app.py`) fixes it, is in the main [README](../README.md#what-changed-from-v0-the-original-course-project). v0 is not imported by v1 and is not run by the tests.
