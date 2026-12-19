"""Two-laptop web demo: Alice (sender), Bob (receiver) and Eve (classical-channel tap).

Run it on Alice's laptop (``python app.py``); Bob opens http://<alice-ip>:5000 on
his own laptop. The quantum hardware (all qubits) is emulated inside this server.

What reaches Bob's laptop, and nothing else (enforced by ``emit_to_bob``):
* ``session``       protocol parameters only (grid size, hops, link fidelity,
                    number of copies). No image name, no norm, no pixels.
* ``bob_batch``     per teleported copy: (a) the raw detector read-out of Bob's
                    qubits, measured *uncorrected*, and (b) the classical
                    correction bits from Alice and the repeaters. Each of the two
                    streams alone is uniformly random; Bob's browser XORs them
                    (Pauli-frame tracking) to get the true outcome.
* ``finished``      resource counters.
Bob's browser builds the image itself from those outcomes and sends its result
back to Alice for verification (Bob -> Alice is allowed).
"""
from __future__ import annotations

import base64
import io
import json
import os
import threading
from pathlib import Path

import numpy as np
from flask import Flask, abort, jsonify, render_template, request, send_from_directory
from flask_socketio import SocketIO, emit, join_room
from PIL import Image

from qimtel.analytics import analytic_channel, flip_probability
from qimtel.encodings import encode_qpie
from qimtel.network import run_image_teleportation
from qimtel.noise import NoiseModel
from qimtel.qhed import classical_gradient, qhed_shot_on_network
from qimtel.readout import psnr, ssim

ROOT = Path(__file__).resolve().parent
GALLERY = ROOT / "gallery"
MANIFEST = json.loads((GALLERY / "manifest.json").read_text())

app = Flask(__name__)
app.config["SECRET_KEY"] = "qimtel-demo"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

BATCH = 64
MAX_SHOTS = 16384
DEFAULT_SHOTS = {2: 512, 4: 1024, 8: 2048, 16: 4096, 32: 8192}

# ---------------------------------------------------------------- wire guard --
BOB_ALLOWED = {
    "session": {"sid", "index", "total", "side", "hops", "shots", "qubits", "fidelity", "flip_q", "task"},
    "bob_batch": {"sid", "copies", "done", "format"},
    "finished": {"sid", "shots", "ebits", "classical_bits", "classical_pixel_bits"},
    "presence": {"sender", "receiver", "eve"},
    "stopped": {"sid", "done"},
}
wire_log: list[dict] = []  # every event the server sent to Bob's room (for the audit endpoint)
_lock = threading.Lock()
_cancel = threading.Event()  # set by Alice's STOP button
_busy = threading.Event()    # a run is in progress (one at a time)


class _Stopped(Exception):
    pass
_sessions: dict[str, dict] = {}  # sid -> Alice-side record (original image, norm), never sent to Bob


def emit_to_bob(event: str, payload: dict) -> None:
    """The only way the server talks to Bob. Refuses any field not on the allow-list."""
    allowed = BOB_ALLOWED.get(event)
    if allowed is None or not set(payload) <= allowed:
        raise RuntimeError(f"blocked: {event} with fields {sorted(set(payload) - (allowed or set()))}")
    data = json.dumps(payload)
    with _lock:
        wire_log.append({"event": event, "bytes": len(data), "fields": sorted(payload)})
    socketio.emit(event, payload, to="receiver")


# -------------------------------------------------------------------- routes --
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/gallery")
def gallery_index():
    return jsonify([{k: e[k] for k in ("id", "side", "name", "license")} for e in MANIFEST])


@app.route("/gallery/<int:side>/<name>.png")
def gallery_image(side: int, name: str):
    # Requested by Alice's page only (Bob's page never asks for it). These are public
    # demo inputs; use an uploaded image for a strictly blind test.
    if not (GALLERY / str(side) / f"{name}.png").exists():
        abort(404)
    return send_from_directory(GALLERY / str(side), f"{name}.png")


@app.route("/api/info")
def info():
    port = int(os.environ.get("QIMTEL_PORT", "5000"))
    return jsonify({"addresses": lan_addresses(), "port": port})


@app.route("/api/wire")
def wire_audit():
    """Summary of everything the server has sent to Bob's room."""
    with _lock:
        by_event: dict[str, dict] = {}
        for w in wire_log:
            e = by_event.setdefault(w["event"], {"messages": 0, "bytes": 0, "fields": set()})
            e["messages"] += 1
            e["bytes"] += w["bytes"]
            e["fields"].update(w["fields"])
    return jsonify({k: {**v, "fields": sorted(v["fields"])} for k, v in by_event.items()})


# ------------------------------------------------------------------ sockets --
_roles: dict[str, str] = {}  # socket id -> role
_live_bob_session: dict = {}  # the session message of the image being teleported right now


def _broadcast_presence() -> None:
    counts = {r: sum(1 for v in _roles.values() if v == r) for r in ("sender", "receiver", "eve")}
    socketio.emit("presence", counts, to=["sender", "eve"])
    emit_to_bob("presence", counts)


@socketio.on("join")
def on_join(data):
    role = data.get("role")
    if role in ("sender", "receiver", "eve"):
        join_room(role)
        _roles[request.sid] = role
        emit("joined", {"role": role})
        _broadcast_presence()
        if role == "receiver" and _live_bob_session:
            # Bob (re)joined mid-image, e.g. after his laptop slept: give him the current
            # session so he can rebuild from the copies that are still to come.
            emit_to_bob("session", dict(_live_bob_session))


@socketio.on("disconnect")
def on_disconnect(*_):
    if _roles.pop(request.sid, None):
        _broadcast_presence()
        if _busy.is_set() and "sender" not in _roles.values():
            _cancel.set()  # Alice left (back button or closed tab): stop her run


def lan_addresses() -> list[str]:
    """Best-effort list of this machine's LAN IPv4 addresses (for Bob's URL)."""
    import socket as _s

    found = []
    try:
        with _s.socket(_s.AF_INET, _s.SOCK_DGRAM) as u:
            u.connect(("10.255.255.255", 1))  # no packet is sent; picks the outward interface
            found.append(u.getsockname()[0])
    except OSError:
        pass
    try:
        for info in _s.getaddrinfo(_s.gethostname(), None, _s.AF_INET):
            found.append(info[4][0])
    except OSError:
        pass
    return [ip for i, ip in enumerate(found) if ip not in found[:i] and not ip.startswith("127.")]


def _load_upload(data_url: str, side: int) -> np.ndarray:
    raw = base64.b64decode(data_url.split(",", 1)[1])
    img = Image.open(io.BytesIO(raw)).convert("L").resize((side, side), Image.BOX)
    return np.asarray(img, dtype=float)


def _load_gallery(gid: str) -> tuple[np.ndarray, int]:
    e = next((m for m in MANIFEST if m["id"] == gid), None)
    if e is None:
        raise ValueError(f"unknown gallery image {gid}")
    img = np.asarray(Image.open(GALLERY / f"{gid}.png").convert("L"), dtype=float)
    return img, e["side"]


def _teleport_one(img: np.ndarray, side: int, label: str, hops: int, shots: int, fidelity: float,
                  task: str, index: int, total: int) -> None:
    sid = os.urandom(6).hex()
    noise = NoiseModel(link_fidelity=fidelity)
    enc = encode_qpie(img)
    n = enc.num_qubits
    q = flip_probability(analytic_channel(noise, hops)) if fidelity < 1 else 0.0
    _sessions[sid] = {"img": img, "norm": enc.side_info["norm"], "label": label, "side": side,
                      "hops": hops, "fidelity": fidelity, "shots": shots, "task": task}
    socketio.emit("alice_session", {"sid": sid, "label": label, "side": side, "index": index,
                                    "total": total, "image": img.astype(int).tolist(), "hops": hops,
                                    "fidelity": fidelity, "task": task, "shots": shots,
                                    "bob_online": "receiver" in _roles.values(),
                                    "eve_online": "eve" in _roles.values()}, to="sender")
    bob_session = {"sid": sid, "index": index, "total": total, "side": side, "hops": hops,
                   "shots": shots, "qubits": n, "fidelity": fidelity, "flip_q": q, "task": task}
    _live_bob_session.clear()
    _live_bob_session.update(bob_session)
    emit_to_bob("session", bob_session)
    socketio.emit("session", {"sid": sid, "side": side, "hops": hops, "shots": shots, "qubits": n,
                              "fidelity": fidelity, "task": task, "index": index, "total": total},
                  to="eve")
    rng = np.random.default_rng()
    done = 0
    while done < shots:
        if _cancel.is_set():
            _live_bob_session.clear()
            stop = {"sid": sid, "done": done}
            emit_to_bob("stopped", stop)
            socketio.emit("stopped", stop, to=["sender", "eve"])
            raise _Stopped
        copies, eve_msgs = [], []
        for _ in range(min(BATCH, shots - done)):
            seed = int(rng.integers(2**63))
            if task == "edges":
                # QHED needs real corrections on the qubits, so the hardware applies them
                net, bob_reg = run_image_teleportation(enc.amplitudes, hops, noise, seed=seed)
                shift = 1 if (done + len(copies)) % 2 == 0 else side
                anc, outcome = qhed_shot_on_network(net, bob_reg, shift)
                copies.append([int(shift == side), anc, outcome])
            else:
                frames: list = []
                net, bob_reg = run_image_teleportation(enc.amplitudes, hops, noise, seed=seed, frames=frames)
                raw = 0
                for qb in bob_reg:  # Bob's detectors read his *uncorrected* qubits
                    raw = (raw << 1) | net.measure("Bob", qb)
                bits = "".join(f"{m.bits[0]}{m.bits[1]}" for m in net.classical_log)
                copies.append([raw, bits])
            # Eve taps the classical channel: she gets every correction bit of every copy,
            # exactly the bit string Bob gets, but none of Bob's detector clicks.
            eve_msgs.append("".join(f"{m.bits[0]}{m.bits[1]}" for m in net.classical_log))
        done += len(copies)
        emit_to_bob("bob_batch", {"sid": sid, "copies": copies, "done": done,
                                  "format": "edges" if task == "edges" else "raw+bits"})
        socketio.emit("classical_bits", {"sid": sid, "msgs": eve_msgs,
                                         "count": sum(len(m) for m in eve_msgs),
                                         "ones": sum(m.count("1") for m in eve_msgs)}, to="eve")
        socketio.emit("progress", {"sid": sid, "done": done, "shots": shots}, to="sender")
        socketio.sleep(0)
    ebits = shots * n * hops
    fin = {"sid": sid, "shots": shots, "ebits": ebits, "classical_bits": 2 * ebits,
           "classical_pixel_bits": side * side * 8}
    _live_bob_session.clear()
    emit_to_bob("finished", fin)
    socketio.emit("finished", fin, to=["sender", "eve"])


def _run(params: dict) -> None:
    hops = int(np.clip(int(params.get("hops", 1)), 1, 5))
    fidelity = float(np.clip(float(params.get("fidelity", 1.0)), 0.5, 1.0))
    task = params.get("task", "reconstruct")
    if task not in ("reconstruct", "edges"):
        raise ValueError("task must be 'reconstruct' or 'edges'")
    jobs = []
    if params.get("gallery") == "all":
        for e in MANIFEST:
            img, side = _load_gallery(e["id"])
            jobs.append((img, side, e["id"]))
    elif params.get("gallery"):
        img, side = _load_gallery(params["gallery"])
        jobs.append((img, side, params["gallery"]))
    else:
        side = int(params.get("side", 16))
        if side not in (2, 4, 8, 16, 32):
            raise ValueError("side must be 2, 4, 8, 16 or 32")
        jobs.append((_load_upload(params["image"], side), side, "upload"))
    for k, (img, side, label) in enumerate(jobs):
        shots = int(params.get("shots") or 0) or DEFAULT_SHOTS[side]
        shots = int(np.clip(shots, 16, MAX_SHOTS))
        _teleport_one(img, side, label, hops, shots, fidelity, task, k + 1, len(jobs))


@socketio.on("teleport_request")
def handle_teleport(params):
    if _roles.get(request.sid) != "sender":
        return
    if _busy.is_set():
        emit("error_msg", {"error": "A run is already in progress. Press STOP first."})
        return
    _busy.set()
    _cancel.clear()
    socketio.emit("run_state", {"running": True}, to="sender")
    socketio.start_background_task(_safe_run, params, request.sid)


@socketio.on("stop_request")
def handle_stop(*_):
    """Alice's STOP button: abort the whole run (current image and any queued ones)."""
    if _roles.get(request.sid) == "sender" and _busy.is_set():
        _cancel.set()


def _safe_run(params, sid):
    try:
        _run(params)
    except _Stopped:
        pass
    except Exception as exc:
        socketio.emit("error_msg", {"error": str(exc)}, to=sid)
    finally:
        _live_bob_session.clear()
        _busy.clear()
        socketio.emit("run_state", {"running": False}, to="sender")


@socketio.on("eve_result")
def on_eve_result(data):
    """Eve's best guess from the correction bits alone; Alice scores it next to Bob's."""
    s = _sessions.get(data.get("sid"))
    if s is None or s["task"] != "reconstruct" or _roles.get(request.sid) != "eve":
        return
    side = s["side"]
    v = np.asarray(data.get("guess") or [], float)
    if v.size != side * side:
        return
    nrm = np.linalg.norm(v)
    eve_img = np.clip(v / nrm * s["norm"] if nrm > 0 else v, 0, 255).reshape(side, side)
    socketio.emit("eve_verification", {
        "sid": data["sid"], "side": side, "image": eve_img.round(1).tolist(),
        "psnr": round(psnr(s["img"], eve_img), 2),
        "ssim": round(ssim(s["img"], eve_img), 3) if side >= 8 else None}, to="sender")


@socketio.on("bob_result")
def on_bob_result(data):
    """Bob reports his reconstruction (sqrt-probabilities, any scale); Alice checks it."""
    s = _sessions.get(data.get("sid"))
    if s is None:
        return
    side = s["side"]
    out = {"sid": data["sid"], "label": s["label"], "side": side, "task": s["task"]}
    if s["task"] == "edges":
        # Bob reports P(ancilla=1, pixel j) per direction; |c_j - c_(j-s)| = 2 sqrt(P) * norm.
        # Alice compares with the classical gradient of her original (Pearson correlation).
        for key, shift in (("edges_h", 1), ("edges_v", side)):
            v = np.asarray(data.get(key) or [], float)
            if v.size != side * side:
                return
            est = 2 * np.sqrt(np.clip(v, 0, None)) * s["norm"]
            ref = classical_gradient(s["img"], shift).reshape(-1)
            corr = float(np.corrcoef(est, ref)[0, 1]) if est.std() > 0 and ref.std() > 0 else 0.0
            out[key] = {"image": est.reshape(side, side).round(1).tolist(), "corr": round(corr, 3),
                        "reference": ref.reshape(side, side).round(1).tolist()}
        socketio.emit("verification", out, to="sender")
        return
    for key in ("raw", "mitigated", "no_correction"):
        v = data.get(key)
        if v is None:
            continue
        v = np.asarray(v, float)
        if v.size != side * side:
            return
        nrm = np.linalg.norm(v)
        bob_img = np.clip(v / nrm * s["norm"] if nrm > 0 else v, 0, 255).reshape(side, side)
        out[key] = {"image": bob_img.round(1).tolist(), "psnr": round(psnr(s["img"], bob_img), 2),
                    "ssim": round(ssim(s["img"], bob_img), 3) if side >= 8 else None}
    socketio.emit("verification", out, to="sender")


if __name__ == "__main__":
    _port = int(os.environ.get("QIMTEL_PORT", "5000"))
    print("\n  QIMTEL is running.")
    print(f"  Alice (this laptop): http://localhost:{_port}")
    for ip in lan_addresses():
        print(f"  Bob (other laptop):  http://{ip}:{_port}")
    print()
    socketio.run(app, debug=False, host=os.environ.get("QIMTEL_HOST", "0.0.0.0"),
                 port=_port, allow_unsafe_werkzeug=True)
