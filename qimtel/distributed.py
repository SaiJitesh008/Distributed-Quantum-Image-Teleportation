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
    python -m qimtel.distributed demo --image diamond_16x16.png --side 8 --hops 2 --shots 300
or start the pieces by hand:
    python -m qimtel.distributed server --hops 2 --port 7000
    python -m qimtel.distributed node Bob   --hops 2 --port 7000 --shots 300 --side 8
    python -m qimtel.distributed node R1    --hops 2 --port 7000 --shots 300 --side 8
    python -m qimtel.distributed node Alice --hops 2 --port 7000 --shots 300 --image diamond_16x16.png --side 8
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
            self.wfile.write((json.dumps(resp) + "\n").encode())
            self.wfile.flush()


class QuantumBackendServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, port: int, hops: int, noise: NoiseModel, seed: int | None = None):
        super().__init__(("127.0.0.1", port), _Handler)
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
                return list(net.bell_measure(node, req["a"], req["b"]))
            if op == "measure":
                return net.measure(node, req["q"])
            if op == "send":
                bits = net.send_classical(node, req["to"], req["kind"], tuple(req.get("bits", ())))
                self.mail[req["to"]].put({"src": node, "kind": req["kind"], "bits": list(bits),
                                          "data": req.get("data")})
                return None
            if op == "eve_log":
                return [[m.src, m.dst, m.kind, list(m.bits)] for m in net.classical_log]
        raise ValueError(f"unknown op {op}")


# ================================================================== client ===

class NodeClient:
    def __init__(self, node: str, port: int):
        self.node = node
        for _ in range(100):
            try:
                self.sock = socket.create_connection(("127.0.0.1", port))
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
             out: str | None = None) -> dict | None:
    c = NodeClient(node, port)
    path = c.path
    i = path.index(node)
    n = 2 * int(np.log2(side))
    stash: list = []
    if node == path[0]:  # ------------------------------------------- Alice
        from .encodings import encode_qpie

        enc = encode_qpie(load_image(image, side))
        c.call("send", to=path[-1], kind="side_info", data={"norm": enc.side_info["norm"], "side": side})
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
        c.call("send", to=path[0], kind="ack")
    from .encodings import decode_qpie

    img = decode_qpie(counts / shots, side, {"norm": info["norm"]})
    eve = c.call("eve_log")
    result = {"image": img.tolist(), "shots": shots, "eve_messages": len(eve),
              "eve_sample": eve[:8]}
    if out:
        Path(out).write_text(json.dumps(result))
    return result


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
        if name == "node":
            p.add_argument("name")
    a = ap.parse_args(argv)
    if a.cmd == "server":
        srv = QuantumBackendServer(a.port, a.hops, NoiseModel(link_fidelity=a.fidelity))
        print(f"quantum backend for path {srv.net.path} on port {a.port}")
        srv.serve_forever()
    elif a.cmd == "node":
        run_node(a.name, a.port, a.shots, a.side, a.image, a.out)
    else:  # demo: one server thread + one OS process per node
        srv = QuantumBackendServer(a.port, a.hops, NoiseModel(link_fidelity=a.fidelity), seed=7)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        procs = []
        for node in reversed(path_for(a.hops)):
            cmd = [sys.executable, "-m", "qimtel.distributed", "node", node, "--port", str(a.port),
                   "--shots", str(a.shots), "--side", str(a.side), "--out", a.out]
            if a.image:
                cmd += ["--image", a.image]
            procs.append(subprocess.Popen(cmd))
        codes = [p.wait() for p in procs]
        srv.shutdown()
        res = json.loads(Path(a.out).read_text())
        ref = load_image(a.image, a.side)
        from .readout import psnr

        print(f"node exit codes {codes}; Bob reconstructed {a.side}x{a.side} image from "
              f"{res['shots']} teleported copies; PSNR = {psnr(ref, np.array(res['image'])):.2f} dB; "
              f"eavesdropper saw {res['eve_messages']} classical messages")


if __name__ == "__main__":
    main()
