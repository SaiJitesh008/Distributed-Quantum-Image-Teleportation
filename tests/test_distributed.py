import threading

import numpy as np

from qimtel.distributed import QuantumBackendServer, load_image, run_node, path_for
from qimtel.noise import NoiseModel
from qimtel.readout import psnr


def test_multi_node_tcp_run():
    port = 7321
    srv = QuantumBackendServer(port, hops=2, noise=NoiseModel(), seed=3)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    results = {}
    threads = []
    for node in path_for(2):
        t = threading.Thread(target=lambda n=node: results.__setitem__(n, run_node(n, port, 400, 4)))
        t.start()
        threads.append(t)
    for t in threads:
        t.join(timeout=120)
    srv.shutdown()
    srv.server_close()
    ref = load_image(None, 4)
    unit = np.array(results["Bob"]["unit_image"])
    assert "norm" not in results["Bob"]
    assert psnr(ref, unit / np.linalg.norm(unit) * np.linalg.norm(ref)) > 20
