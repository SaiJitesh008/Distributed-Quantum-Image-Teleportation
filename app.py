"""Web demo: Alice (sender), Bob (receiver) and Eve (classical-channel tap) in separate browser tabs.

What each role receives over Socket.IO is exactly what that party would have
in a real network:
* Bob  -> only his own measurement outcomes (one basis index per teleported
          copy) plus the classical side information (the image norm).
* Eve  -> every classical bit sent between nodes (Pauli corrections and swap
          outcomes). They are uniformly random and carry no image information.
* Alice-> progress only.
No role ever receives a state vector.
"""
from __future__ import annotations

import base64
import io

import numpy as np
from flask import Flask, render_template, request
from flask_socketio import SocketIO, emit, join_room
from PIL import Image

from qimtel.analytics import analytic_channel, flip_probability, invert_bitflip
from qimtel.encodings import encode_qpie
from qimtel.network import run_image_teleportation
from qimtel.qhed import qhed_shot_on_network
from qimtel.noise import NoiseModel

app = Flask(__name__)
app.config["SECRET_KEY"] = "qimtel-demo"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

BATCH = 64
MAX_SHOTS = 8192


@app.route("/")
def index():
    return render_template("index.html")


@socketio.on("join")
def on_join(data):
    role = data.get("role")
    if role in ("sender", "receiver", "eve"):
        join_room(role)
        emit("joined", {"role": role})


def _decode_upload(data_url: str, side: int) -> np.ndarray:
    raw = base64.b64decode(data_url.split(",", 1)[1])
    img = Image.open(io.BytesIO(raw)).convert("L").resize((side, side), Image.LANCZOS)
    return np.asarray(img, dtype=float)


def _run(params: dict) -> None:
    side = int(params.get("side", 16))
    if side not in (4, 8, 16, 32):
        raise ValueError("side must be 4, 8, 16 or 32")
    hops = int(np.clip(int(params.get("hops", 2)), 1, 4))
    shots = int(np.clip(int(params.get("shots", 1024)), 1, MAX_SHOTS))
    fidelity = float(np.clip(float(params.get("fidelity", 1.0)), 0.5, 1.0))
    task = params.get("task", "reconstruct")
    if task not in ("reconstruct", "edges"):
        raise ValueError("task must be 'reconstruct' or 'edges'")
    noise = NoiseModel(link_fidelity=fidelity)
    img = _decode_upload(params["image"], side)
    enc = encode_qpie(img)
    n = enc.num_qubits
    q = flip_probability(analytic_channel(noise, hops)) if fidelity < 1 else 0.0

    # classical side information Bob needs, announced over the classical channel
    socketio.emit("session", {"side": side, "hops": hops, "shots": shots, "qubits": n,
                              "norm": enc.side_info["norm"], "fidelity": fidelity,
                              "flip_q": q, "task": task}, to="receiver")
    socketio.emit("session", {"side": side, "hops": hops, "shots": shots, "qubits": n,
                              "fidelity": fidelity}, to="eve")
    rng = np.random.default_rng()
    counts = np.zeros(2**n)
    done = 0
    while done < shots:
        batch_outcomes, eve_bits = [], []
        for _ in range(min(BATCH, shots - done)):
            net, bob_reg = run_image_teleportation(enc.amplitudes, hops=hops, noise=noise,
                                                   seed=int(rng.integers(2**63)))
            if task == "edges":  # Bob runs QHED on the received state, alternating directions
                shift = 1 if (done + len(batch_outcomes)) % 2 == 0 else side
                anc, outcome = qhed_shot_on_network(net, bob_reg, shift)
                batch_outcomes.append([int(shift == side), anc, outcome])
            else:
                outcome = 0
                for qb in bob_reg:
                    outcome = (outcome << 1) | net.measure("Bob", qb)
                batch_outcomes.append(outcome)
                counts[outcome] += 1
            eve_bits.extend(b for m in net.classical_log for b in m.bits)
        done += len(batch_outcomes)
        payload = {"outcomes": batch_outcomes, "done": done}
        if q > 0 and task == "reconstruct":  # Bob's own post-processing, shown alongside the raw estimate
            mit = invert_bitflip(counts / done, q)
            payload["mitigated"] = (np.sqrt(mit) * enc.side_info["norm"]).tolist()
        socketio.emit("measurements", payload, to="receiver")
        socketio.emit("classical_bits", {"bits": eve_bits[:512], "count": len(eve_bits),
                                         "ones": int(sum(eve_bits))}, to="eve")
        socketio.emit("progress", {"done": done, "shots": shots}, to="sender")
        socketio.sleep(0)
    ebits = shots * n * hops
    socketio.emit("finished", {"shots": shots, "ebits": ebits,
                               "classical_bits": 2 * ebits,
                               "classical_pixel_bits": side * side * 8}, to=["sender", "receiver", "eve"])


@socketio.on("teleport_request")
def handle_teleport(params):
    try:
        socketio.start_background_task(_safe_run, params, request.sid)
    except Exception as exc:  # pragma: no cover
        emit("error_msg", {"error": str(exc)})


def _safe_run(params, sid):
    try:
        _run(params)
    except Exception as exc:
        socketio.emit("error_msg", {"error": str(exc)}, to=sid)


if __name__ == "__main__":
    import os

    socketio.run(app, debug=False, host=os.environ.get("QIMTEL_HOST", "0.0.0.0"),
                 port=int(os.environ.get("QIMTEL_PORT", "5000")), allow_unsafe_werkzeug=True)
