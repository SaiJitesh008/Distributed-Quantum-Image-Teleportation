const socket = io();
let role = null;

function setRole(r) {
    role = r;
    document.getElementById('role-selector').style.display = 'none';
    const panel = {sender: 'sender-node', receiver: 'receiver-node', eve: 'eve-node'}[r];
    document.getElementById(panel).classList.remove('hidden');
    socket.emit('join', {role: r});
}
socket.on('connect', () => { if (role) socket.emit('join', {role}); });

/* ---------------- Alice ---------------- */
const fileInput = document.getElementById('file-input');
const senderPreview = document.getElementById('sender-preview');
const senderStatus = document.getElementById('sender-status');
let currentImageData = null;

fileInput.addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = (ev) => {
        currentImageData = ev.target.result;
        senderPreview.src = currentImageData;
        document.getElementById('sender-preview-container').classList.remove('hidden');
        senderStatus.innerText = 'Ready.';
    };
    reader.readAsDataURL(file);
});

document.getElementById('teleport-btn').addEventListener('click', () => {
    if (!currentImageData) return;
    const val = (id) => document.getElementById(id).value;
    socket.emit('teleport_request', {
        image: currentImageData, side: +val('side'), hops: +val('hops'),
        fidelity: +val('fidelity'), shots: +val('shots'), task: val('task'),
    });
    senderStatus.innerText = 'Preparing and teleporting copies...';
});
socket.on('progress', (d) => {
    senderStatus.innerText = `Teleported ${d.done} / ${d.shots} copies (each copy is destroyed at Alice by her Bell measurement).`;
});
socket.on('error_msg', (d) => { senderStatus.innerText = 'Error: ' + d.error; });

/* ---------------- Bob ---------------- */
let session = null, counts = null, total = 0, edgeHits = null, edgeUsed = null;
socket.on('session', (s) => {
    if (role === 'receiver') {
        session = s; counts = new Float64Array(1 << s.qubits); total = 0;
        edgeHits = [new Float64Array(1 << s.qubits), new Float64Array(1 << s.qubits)]; edgeUsed = [0, 0];
        const edges = s.task === 'edges';
        document.getElementById('raw-title').innerText = edges ? 'HORIZONTAL EDGES' : 'RAW ESTIMATE';
        document.getElementById('mit-title').innerText = edges ? 'VERTICAL EDGES' : 'NOISE-INVERTED';
        document.getElementById('mitigated-wrapper').style.display = (edges || s.flip_q > 0) ? '' : 'none';
        log(`[classical] session: ${s.side}x${s.side}, ${s.qubits} qubits, ${s.hops} hop(s), F=${s.fidelity}, norm=${s.norm.toFixed(2)}`);
        document.getElementById('receiver-status').innerText = 'Measuring teleported copies...';
    } else if (role === 'eve') {
        eveBits = []; eveOnes = 0; eveCount = 0;
    }
});
socket.on('measurements', (d) => {
    if (role !== 'receiver' || !session) return;
    total = d.done;
    if (session.task === 'edges') {
        // each outcome = [direction, ancilla bit, position]; keep ancilla = 1 (edge) events
        for (const [dir, anc, pos] of d.outcomes) { edgeUsed[dir] += 1; if (anc === 1) edgeHits[dir][pos] += 1; }
        ['restored-canvas', 'mitigated-canvas'].forEach((id, dir) => {
            const vals = Array.from(edgeHits[dir], (h) => 2 * Math.sqrt(h / Math.max(edgeUsed[dir], 1)) * session.norm);
            const mx = Math.max(...vals, 1e-9);
            drawGray(document.getElementById(id), vals.map((v) => 255 * v / mx), session.side);
        });
        document.getElementById('receiver-status').innerText = `${total} / ${session.shots} copies processed by QHED`;
        return;
    }
    for (const o of d.outcomes) counts[o] += 1;
    const raw = Array.from(counts, (c) => Math.sqrt(c / total) * session.norm);
    drawGray(document.getElementById('restored-canvas'), raw, session.side);
    if (d.mitigated) drawGray(document.getElementById('mitigated-canvas'), d.mitigated, session.side);
    document.getElementById('receiver-status').innerText = `${total} / ${session.shots} copies measured`;
});
socket.on('finished', (d) => {
    const msg = `Done: ${d.shots} copies, ${d.ebits} EPR pairs, ${d.classical_bits} classical bits (sending the raw pixels classically would take ${d.classical_pixel_bits} bits).`;
    if (role === 'receiver') {
        document.getElementById('receiver-status').innerText = msg;
        document.getElementById('download-btn').classList.remove('hidden');
    } else if (role === 'sender') {
        senderStatus.innerText = msg;
    } else if (role === 'eve') {
        document.getElementById('eve-stats').innerText += ' ' + msg;
    }
});
function log(t) {
    const e = document.createElement('div'); e.className = 'log-entry'; e.innerText = t;
    document.getElementById('packet-log').prepend(e);
}
function drawGray(canvas, values, n) {
    canvas.width = n; canvas.height = n;
    const ctx = canvas.getContext('2d');
    const im = ctx.createImageData(n, n);
    for (let i = 0; i < n * n; i++) {
        const v = Math.max(0, Math.min(255, values[i]));
        im.data[4 * i] = im.data[4 * i + 1] = im.data[4 * i + 2] = v; im.data[4 * i + 3] = 255;
    }
    ctx.putImageData(im, 0, 0);
}
function downloadRestored() {
    const link = document.createElement('a');
    link.download = 'bob_reconstruction.png';
    link.href = document.getElementById('restored-canvas').toDataURL();
    link.click();
}

/* ---------------- Eve ---------------- */
let eveBits = [], eveOnes = 0, eveCount = 0;
socket.on('classical_bits', (d) => {
    if (role !== 'eve') return;
    eveBits = eveBits.concat(d.bits).slice(-4096);
    eveOnes += d.ones; eveCount += d.count;
    const side = 64, vals = new Array(side * side).fill(0);
    eveBits.forEach((b, i) => { vals[i] = b * 255; });
    drawGray(document.getElementById('eve-canvas'), vals, side);
    document.getElementById('eve-stats').innerText =
        `${eveCount} bits intercepted, fraction of ones = ${(eveOnes / eveCount).toFixed(4)} (0.5 = no information).`;
});
