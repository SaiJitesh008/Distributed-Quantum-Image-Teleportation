"""Multi-process deployment: every network node is its own OS process.

Architecture (the same split SimulaQron uses):

* ``QuantumBackendServer`` plays the role of the physical hardware. It holds
  the joint quantum state in a ``QuantumNetwork`` and accepts node-scoped
  operations over TCP (newline-delimited JSON). A connection identifies as one
  node and can only operate on qubits that node holds.
* Classical messages between nodes go through per-node mailboxes on the same
  server, and every one is appended to an eavesdropper log.
* ``run_node`` is the program each node runs (Alice, repeaters, Bob). The node
  processes share nothing in memory; Bob only ever sees measurement outcomes
  and classical bits.

Usage:
    python -m qimtel.distributed demo --image assets/diamond_16x16.png --side 8 --hops 2 --shots 300
or start the pieces by hand:
    python -m qimtel.distributed server --hops 2 --port 7000
    python -m qimtel.distributed node Bob   --hops 2 --port 7000 --shots 300 --side 8
    python -m qimtel.distributed node R1    --hops 2 --port 7000 --shots 300 --side 8
    python -m qimtel.distributed node Alice --hops 2 --port 7000 --shots 300 --image assets/diamond_16x16.png --side 8
"""
from __future__ import annotations

import argparse
import json
import queue
import socket
import socketserver
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

from .network import OwnershipError, QuantumNetwork
from .noise import NoiseModel


def path_for(hops: int) -> list[str]:
    return ["Alice"] + [f"R{i}" for i in range(1, hops)] + ["Bob"]


# ================================================================= server ===

class _Handler(socketserver.StreamRequestHandler):
    def handle(self):
        srv: QuantumBackendServer = self.server  # type: ignore[assignment]
        node = None
        for raw in self.rfile:
            req = json.loads(raw)
            if node is not None:
                t = srv.traffic.setdefault(node, {"rpc_calls": 0, "bytes_in": 0, "bytes_out": 0})
                t["rpc_calls"] += 1
                t["bytes_in"] += len(raw)
                if b'"re"' in raw or b'"im"' in raw:  # positive control: amplitudes do flow *from* Alice
                    t["amplitude_messages_in"] = t.get("amplitude_messages_in", 0) + 1
            try:
                if req["op"] == "hello":
                    node = req["node"]
                    if node not in srv.net.path:
                        raise ValueError(f"unknown node {node}")
                    resp = {"ok": True, "path": srv.net.path}
                else:
                    if node is None:
                        raise PermissionError("say hello first")
                    resp = {"ok": True, "result": srv.dispatch(node, req)}
            except (OwnershipError, ValueError, KeyError, PermissionError, queue.Empty) as exc:
                resp = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
            out = (json.dumps(resp) + "\n").encode()
            if node is not None and node in srv.traffic:
                srv.traffic[node]["bytes_out"] += len(out)
                # audit: does anything amplitude- or image-like go to this node?
                if any(tag in out for tag in (b'"re"', b'"im"', b'norm', b'pixel', b'image')):
                    srv.traffic[node]["image_like_messages"] = srv.traffic[node].get("image_like_messages", 0) + 1
            self.wfile.write(out)
            self.wfile.flush()


class QuantumBackendServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, port: int, hops: int, noise: NoiseModel, seed: int | None = None,
                 bind: str = "127.0.0.1"):
        super().__init__((bind, port), _Handler)
        self.traffic: dict[str, dict[str, int]] = {}
        self.net = QuantumNetwork(path=path_for(hops), noise=noise, seed=seed)
        self.lock = threading.Lock()
        self.mail: dict[str, queue.Queue] = {n: queue.Queue() for n in self.net.path}

    def dispatch(self, node: str, req: dict):
        op = req["op"]
        if op == "recv":  # blocking read of this node's mailbox (outside the lock)
            msg = self.mail[node].get(timeout=req.get("timeout", 60))
            return msg
        with self.lock:
            net = self.net
            if op == "prepare":
                amps = np.array(req["re"]) + 1j * np.array(req["im"])
                return net.prepare(node, amps)
            if op == "epr":  # node creates a pair with neighbour; neighbour is heralded
                mine, theirs = net.distribute_epr(node, req["to"])
                self.mail[req["to"]].put({"src": node, "kind": "herald", "qubit": theirs})
                return mine
            if op == "gate":
                net.gate(node, req["gate"], req["q"])
                return None
            if op == "bsm":
                out = list(net.bell_measure(node, req["a"], req["b"]))
                if node == net.path[0]:
                    net.resources.bsm += 1
                else:
                    net.resources.swaps += 1
                return out
            if op == "measure":
                return net.measure(node, req["q"])
            if op == "send":
                bits = net.send_classical(node, req["to"], req["kind"], tuple(req.get("bits", ())))
                self.mail[req["to"]].put({"src": node, "kind": req["kind"], "bits": list(bits),
                                          "data": req.get("data")})
                return None
            if op == "stats":
                return {"resources": net.resources.as_dict(),
                        "classical_messages": len(net.classical_log),
                        "traffic": self.traffic}
            if op == "eve_log":
                return [[m.src, m.dst, m.kind, list(m.bits)] for m in net.classical_log]
        raise ValueError(f"unknown op {op}")


# ================================================================== client ===

class NodeClient:
    def __init__(self, node: str, port: int, host: str = "127.0.0.1"):
        self.node = node
        for _ in range(100):
            try:
                self.sock = socket.create_connection((host, port))
                break
            except OSError:
                time.sleep(0.1)
        else:  # pragma: no cover
            raise ConnectionError("backend server not reachable")
        self.f = self.sock.makefile("rw")
        self.path = self.call("hello", node=node)["path"]

    def call(self, op: str, **kw):
        self.f.write(json.dumps({"op": op, **kw}) + "\n")
        self.f.flush()
        resp = json.loads(self.f.readline())
        if not resp["ok"]:
            raise RuntimeError(resp["error"])
        return resp.get("result", resp)

    def recv(self, kind: str, stash: list, src: str | None = None) -> dict:
        """Next message of ``kind`` (and from ``src``), FIFO per sender."""
        def match(m):
            return m["kind"] == kind and (src is None or m["src"] == src)
        for i, m in enumerate(stash):
            if match(m):
                return stash.pop(i)
        while True:
            m = self.call("recv")
            if match(m):
                return m
            stash.append(m)


def load_image(path: str | None, side: int) -> np.ndarray:
    from PIL import Image

    if path and Path(path).exists():
        img = Image.open(path).convert("L").resize((side, side), Image.LANCZOS)
        return np.asarray(img, dtype=float)
    y, x = np.mgrid[0:side, 0:side]
    return ((x + y) / (2 * (side - 1)) * 255.0).astype(float)


def run_node(node: str, port: int, shots: int, side: int, image: str | None = None,
             out: str | None = None, host: str = "127.0.0.1") -> dict | None:
    c = NodeClient(node, port, host)
    path = c.path
    i = path.index(node)
    n = 2 * int(np.log2(side))
    stash: list = []
    if node == path[0]:  # ------------------------------------------- Alice
        from .encodings import encode_qpie

        enc = encode_qpie(load_image(image, side))
        # only the protocol parameter crosses; the image norm stays with Alice
        c.call("send", to=path[-1], kind="side_info", data={"side": side})
        for _ in range(shots):
            reg = c.call("prepare", re=enc.amplitudes.real.tolist(), im=enc.amplitudes.imag.tolist())
            for q in reg:
                link = c.call("epr", to=path[1])
                z, x = c.call("bsm", a=q, b=link)
                c.call("send", to=path[-1], kind="teleport", bits=[z, x])
            c.recv("ack", stash)  # Bob finished measuring this copy
        return None
    if node != path[-1]:  # ---------------------------------------- repeater
        for _ in range(shots * n):
            left = c.recv("herald", stash)["qubit"]
            right = c.call("epr", to=path[i + 1])
            z, x = c.call("bsm", a=left, b=right)
            c.call("send", to=path[-1], kind="swap", bits=[z, x])
        return None
    # ----------------------------------------------------------------- Bob
    info = c.recv("side_info", stash)["data"]
    counts = np.zeros(2**n)
    snapshots: dict[int, list] = {}
    t0 = time.perf_counter()
    for _ in range(shots):
        mine = []
        for _ in range(n):
            q = c.recv("herald", stash)["qubit"]
            xf = zf = 0
            for rep in path[1:-1]:
                b = c.recv("swap", stash, src=rep)["bits"]
                zf ^= b[0]
                xf ^= b[1]
            b = c.recv("teleport", stash)["bits"]
            if b[1] ^ xf:
                c.call("gate", gate="X", q=q)
            if b[0] ^ zf:
                c.call("gate", gate="Z", q=q)
            mine.append(q)
        idx = 0
        for q in mine:
            idx = (idx << 1) | c.call("measure", q=q)
        counts[idx] += 1
        done = int(counts.sum())
        if done & (done - 1) == 0 and done >= 16:  # snapshot at powers of two
            snapshots[done] = counts.tolist()
        c.call("send", to=path[0], kind="ack")
    from .encodings import decode_qpie

    elapsed = time.perf_counter() - t0
    # Bob knows the image only up to brightness: sqrt of his estimated probabilities
    unit = np.sqrt(counts / shots).reshape(side, side)
    eve = c.call("eve_log")
    stats = c.call("stats")
    eve_bits = [b for m in eve if m[2] in ("swap", "teleport") for b in m[3]]
    result = {"unit_image": unit.tolist(), "counts": counts.tolist(), "shots": shots,
              "seconds": elapsed, "snapshots": snapshots, "eve_messages": len(eve),
              "eve_bits": len(eve_bits), "eve_fraction_ones": float(np.mean(eve_bits)) if eve_bits else None,
              "eve_sample": eve[:8], "stats": stats}
    if out:
        Path(out).write_text(json.dumps(result))
    return result


# ================================================================ helper ===

def run_network(side: int, hops: int, shots: int, fidelity: float = 1.0, image: str | None = None,
                port: int = 7000, seed: int = 7, out: str | None = None) -> dict:
    """Start a backend server thread and one OS process per node; return Bob's result."""
    import tempfile

    out = out or tempfile.mktemp(suffix=".json")
    srv = QuantumBackendServer(port, hops, NoiseModel(link_fidelity=fidelity), seed=seed)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    procs = []
    t0 = time.perf_counter()
    for node in reversed(path_for(hops)):
        cmd = [sys.executable, "-m", "qimtel.distributed", "node", node, "--port", str(port),
               "--shots", str(shots), "--side", str(side), "--out", out]
        if image:
            cmd += ["--image", image]
        procs.append(subprocess.Popen(cmd, cwd=str(Path(__file__).resolve().parents[1])))
    codes = [p.wait() for p in procs]
    wall = time.perf_counter() - t0
    srv.shutdown()
    srv.server_close()
    if any(codes):
        raise RuntimeError(f"node processes failed: {codes}")
    res = json.loads(Path(out).read_text())
    res["wall_seconds"] = wall
    res["node_processes"] = len(procs)
    # evaluator side (knows the original): restore absolute brightness for scoring
    from .encodings import decode_qpie, encode_qpie

    enc = encode_qpie(load_image(image, side))
    res["image"] = decode_qpie(np.array(res["counts"]) / res["shots"], side, enc.side_info).tolist()
    return res


# ==================================================================== CLI ===

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("server", "node", "demo"):
        p = sub.add_parser(name)
        p.add_argument("--port", type=int, default=7000)
        p.add_argument("--hops", type=int, default=2)
        p.add_argument("--fidelity", type=float, default=1.0, help="link EPR fidelity")
        p.add_argument("--shots", type=int, default=200)
        p.add_argument("--side", type=int, default=8)
        p.add_argument("--image", default=None)
        p.add_argument("--out", default="distributed_result.json")
        p.add_argument("--bind", default="127.0.0.1", help="server: interface to listen on (0.0.0.0 for LAN)")
        p.add_argument("--server", default="127.0.0.1", help="node: address of the backend server")
        if name == "node":
            p.add_argument("name")
    a = ap.parse_args(argv)
    if a.cmd == "server":
        srv = QuantumBackendServer(a.port, a.hops, NoiseModel(link_fidelity=a.fidelity), bind=a.bind)
        print(f"quantum backend for path {srv.net.path} on {a.bind}:{a.port}")
        srv.serve_forever()
    elif a.cmd == "node":
        run_node(a.name, a.port, a.shots, a.side, a.image, a.out, host=a.server)
    else:  # demo: one server thread + one OS process per node
        res = run_network(a.side, a.hops, a.shots, a.fidelity, a.image, a.port, out=a.out)
        ref = load_image(a.image, a.side)
        from .readout import psnr

        print(f"{res['node_processes']} node processes; Bob reconstructed {a.side}x{a.side} image from "
              f"{res['shots']} teleported copies; PSNR = {psnr(ref, np.array(res['image'])):.2f} dB; "
              f"eavesdropper saw {res['eve_messages']} classical messages")


if __name__ == "__main__":
    main()
