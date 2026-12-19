"""The web demo must never send image information to Bob's laptop, yet Bob must recover the image."""
import json

import numpy as np
import pytest

pytest.importorskip("flask_socketio")

import app as webapp  # noqa: E402
from qimtel.readout import psnr  # noqa: E402

ALLOWED = {"joined", "presence", "session", "bob_batch", "finished"}


def _clients():
    a = webapp.socketio.test_client(webapp.app)
    b = webapp.socketio.test_client(webapp.app)
    a.emit("join", {"role": "sender"})
    b.emit("join", {"role": "receiver"})
    return a, b


def _bob_decode(events):
    """What Bob's browser does: XOR detector clicks with the x correction bits."""
    sess = next(e["args"][0] for e in events if e["name"] == "session")
    n, h = sess["qubits"], sess["hops"]
    raw_c, corr_c = np.zeros(2**n), np.zeros(2**n)
    for e in events:
        if e["name"] != "bob_batch":
            continue
        for raw, bits in e["args"][0]["copies"]:
            xmask = 0
            for i in range(n):
                x = 0
                for j in range(h):
                    x ^= int(bits[2 * (i * h + j) + 1])
                xmask = (xmask << 1) | x
            raw_c[raw] += 1
            corr_c[raw ^ xmask] += 1
    return sess, raw_c, corr_c


def test_bob_receives_no_image_information_but_recovers_image():
    a, b = _clients()
    webapp._run({"gallery": "8/phantom", "hops": 2, "fidelity": 1.0, "shots": 2048})
    events = b.get_received()
    assert {e["name"] for e in events} <= ALLOWED
    blob = json.dumps([e["args"] for e in events])
    for word in ("phantom", "norm", "image", "pixels", "amplitude"):
        assert word not in blob
    for e in events:  # every number Bob gets is an integer except the two link parameters
        if e["name"] == "bob_batch":
            assert all(isinstance(r, int) and set(bits) <= {"0", "1"} for r, bits in e["args"][0]["copies"])
    sess, raw_c, corr_c = _bob_decode(events)
    img = webapp._load_gallery("8/phantom")[0]
    norm = np.linalg.norm(img)
    rebuilt = np.sqrt(corr_c / corr_c.sum()) * norm
    noise_only = np.sqrt(raw_c / raw_c.sum()) * norm
    assert psnr(img, rebuilt.reshape(8, 8)) > 22
    assert psnr(img, noise_only.reshape(8, 8)) < psnr(img, rebuilt.reshape(8, 8)) - 6
    # the detector stream alone is close to uniform over all 64 outcomes
    assert (raw_c > 0).sum() >= 60


def test_emit_guard_blocks_image_fields():
    with pytest.raises(RuntimeError):
        webapp.emit_to_bob("session", {"sid": "x", "norm": 3.0})
    with pytest.raises(RuntimeError):
        webapp.emit_to_bob("image", {"pixels": [1, 2]})


def test_verification_loop_reaches_alice():
    a, b = _clients()
    webapp._run({"gallery": "4/retina", "hops": 1, "fidelity": 1.0, "shots": 1024})
    sess, _, corr_c = _bob_decode(b.get_received())
    b.emit("bob_result", {"sid": sess["sid"], "raw": np.sqrt(corr_c / corr_c.sum()).tolist()})
    ver = [e for e in a.get_received() if e["name"] == "verification"]
    assert ver and ver[0]["args"][0]["raw"]["psnr"] > 20


def test_edge_detection_result_reaches_alice():
    """QHED runs used to stay on 'waiting' at Alice: Bob now reports his edge maps."""
    a, b = _clients()
    webapp._run({"gallery": "8/phantom", "hops": 1, "fidelity": 1.0, "shots": 4096, "task": "edges"})
    events = b.get_received()
    assert {e["name"] for e in events} <= ALLOWED
    sess = next(e["args"][0] for e in events if e["name"] == "session")
    hits, used = [np.zeros(64), np.zeros(64)], [0, 0]
    for e in events:
        if e["name"] == "bob_batch":
            for d, anc, pos in e["args"][0]["copies"]:
                used[d] += 1
                hits[d][pos] += anc
    b.emit("bob_result", {"sid": sess["sid"], "edges_h": (hits[0] / used[0]).tolist(),
                          "edges_v": (hits[1] / used[1]).tolist()})
    ver = [e["args"][0] for e in a.get_received() if e["name"] == "verification"]
    assert ver and ver[0]["task"] == "edges"
    assert ver[0]["edges_h"]["corr"] > 0.8 and ver[0]["edges_v"]["corr"] > 0.8


def test_bob_rejoining_mid_image_gets_the_current_session():
    a, b = _clients()
    webapp._live_bob_session.update({"sid": "abc", "index": 1, "total": 1, "side": 4, "hops": 1,
                                     "shots": 64, "qubits": 4, "fidelity": 1.0, "flip_q": 0.0,
                                     "task": "reconstruct"})
    try:
        late = webapp.socketio.test_client(webapp.app)
        late.emit("join", {"role": "receiver"})
        got = [e for e in late.get_received() if e["name"] == "session"]
        assert got and got[0]["args"][0]["sid"] == "abc"
    finally:
        webapp._live_bob_session.clear()


def test_stop_aborts_the_run_and_tells_bob():
    a, b = _clients()
    webapp._cancel.set()
    try:
        with pytest.raises(webapp._Stopped):
            webapp._run({"gallery": "all", "hops": 1, "fidelity": 1.0, "shots": 256})
    finally:
        webapp._cancel.clear()
    events = b.get_received()
    assert {e["name"] for e in events} <= ALLOWED | {"stopped"}
    assert [e["name"] for e in events].count("session") == 1  # nothing after the first image
    assert any(e["name"] == "stopped" for e in events)
    assert any(e["name"] == "stopped" for e in a.get_received())
    assert not webapp._live_bob_session


def test_second_run_is_refused_while_busy_and_stop_needs_alice():
    a, b = _clients()
    webapp._busy.set()
    try:
        a.emit("teleport_request", {"gallery": "2/grass"})
        assert any(e["name"] == "error_msg" for e in a.get_received())
        b.emit("stop_request")  # Bob cannot stop Alice's run
        assert not webapp._cancel.is_set()
        a.emit("stop_request")
        assert webapp._cancel.is_set()
    finally:
        webapp._busy.clear()
        webapp._cancel.clear()


def test_eve_gets_bits_only_and_her_guess_is_noise():
    a, b = _clients()
    e = webapp.socketio.test_client(webapp.app)
    e.emit("join", {"role": "eve"})
    e.get_received()
    webapp._run({"gallery": "8/phantom", "hops": 2, "fidelity": 1.0, "shots": 2048})
    events = e.get_received()
    blob = json.dumps([ev["args"] for ev in events])
    for word in ("phantom", "norm", "pixels", "amplitude", "copies"):
        assert word not in blob
    sess = next(ev["args"][0] for ev in events if ev["name"] == "session")
    n, h = sess["qubits"], sess["hops"]
    hist = np.zeros(2**n)
    for ev in events:
        if ev["name"] == "classical_bits":
            for bits in ev["args"][0]["msgs"]:
                xmask = 0
                for i in range(n):
                    x = 0
                    for j in range(h):
                        x ^= int(bits[2 * (i * h + j) + 1])
                    xmask = (xmask << 1) | x
                hist[xmask] += 1
    assert hist.sum() == 2048
    e.emit("eve_result", {"sid": sess["sid"], "guess": np.sqrt(hist / hist.sum()).tolist()})
    ver = [ev["args"][0] for ev in a.get_received() if ev["name"] == "eve_verification"]
    # Bob gets > 22 dB on the same run (first test); Eve's guess is no better than noise
    assert ver and ver[0]["psnr"] < 16 and abs(ver[0]["ssim"]) < 0.2
