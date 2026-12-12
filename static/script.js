const socket = io();
let role = null;
const $ = (id) => document.getElementById(id);

function setRole(r) {
    role = r;
    $('role-selector').style.display = 'none';
    $({sender: 'sender-node', receiver: 'receiver-node', eve: 'eve-node'}[r]).classList.remove('hidden');
    socket.emit('join', {role: r});
    if (r === 'sender') loadGallery();
    if (r === 'receiver') installWireInspector();
}
socket.on('connect', () => { if (role) socket.emit('join', {role}); });

function drawGray(canvas, values, n, normalise = false) {
    canvas.width = n; canvas.height = n;
    const ctx = canvas.getContext('2d');
    const im = ctx.createImageData(n, n);
    const mx = normalise ? Math.max(...values, 1e-12) : 255;
    for (let i = 0; i < n * n; i++) {
        const v = Math.max(0, Math.min(255, 255 * values[i] / mx));
        im.data[4 * i] = im.data[4 * i + 1] = im.data[4 * i + 2] = v; im.data[4 * i + 3] = 255;
    }
    ctx.putImageData(im, 0, 0);
}
function newCanvas() { const c = document.createElement('canvas'); return c; }

/* ============================ ALICE ============================ */
let selected = null, uploadData = null;
const aliceRows = {};

async function loadGallery() {
    const items = await (await fetch('/api/gallery')).json();
    const g = $('gallery');
    for (const side of [16, 8, 4, 2]) {
        for (const it of items.filter((x) => x.side === side)) {
            const d = document.createElement('div');
            d.className = 'gitem';
            d.title = it.license;
            d.innerHTML = `<img src="/gallery/${it.id}.png" alt="${it.name}">${it.name}<br>${side}x${side}`;
            d.onclick = () => {
                document.querySelectorAll('.gitem').forEach((e) => e.classList.remove('sel'));
                d.classList.add('sel'); selected = it.id; $('teleport-selected').disabled = false;
            };
            g.appendChild(d);
        }
    }
}
function params() {
    return {hops: +$('hops').value, fidelity: +$('fidelity').value, shots: +$('shots').value, task: $('task').value};
}
$('teleport-selected').onclick = () => { if (selected) socket.emit('teleport_request', {...params(), gallery: selected}); };
$('teleport-all').onclick = () => socket.emit('teleport_request', {...params(), gallery: 'all'});
$('file-input').addEventListener('change', (e) => {
    const f = e.target.files[0]; if (!f) return;
    const r = new FileReader();
    r.onload = (ev) => socket.emit('teleport_request', {...params(), image: ev.target.result, side: +$('side').value});
    r.readAsDataURL(f);
});
socket.on('alice_session', (s) => {
    if (role !== 'sender') return;
    const tr = document.createElement('tr');
    const c0 = newCanvas(); drawGray(c0, s.image.flat(), s.side);
    tr.innerHTML = `<td>${s.label}<br>${s.side}x${s.side}</td><td></td><td></td><td></td><td></td>`;
    tr.children[1].appendChild(c0);
    $('verify-table').querySelector('tbody').prepend(tr);
    aliceRows[s.sid] = tr;
    $('sender-status').innerText = `Teleporting ${s.label} (${s.index}/${s.total})...`;
});
socket.on('progress', (d) => {
    if (role === 'sender') $('sender-status').innerText = `Copy ${d.done}/${d.shots} teleported (each copy is destroyed at Alice by her Bell measurement).`;
});
socket.on('verification', (v) => {
    const tr = aliceRows[v.sid]; if (!tr) return;
    ['no_correction', 'raw', 'mitigated'].forEach((k, j) => {
        const cell = tr.children[2 + j]; cell.innerHTML = '';
        if (!v[k]) { cell.innerText = '-'; return; }
        const c = newCanvas(); drawGray(c, v[k].image.flat(), v.side); cell.appendChild(c);
        cell.appendChild(document.createElement('br'));
        cell.append(`PSNR ${v[k].psnr} dB` + (v[k].ssim !== null && v[k].ssim !== undefined ? `, SSIM ${v[k].ssim}` : ''));
    });
});
socket.on('error_msg', (d) => { if ($('sender-status')) $('sender-status').innerText = 'Error: ' + d.error; });

/* ============================ BOB ============================ */
let S = null;  // current session
socket.on('session', (s) => {
    if (role === 'eve') { eveBits = []; eveOnes = 0; eveCount = 0; return; }
    if (role !== 'receiver') return;
    const dim = 1 << s.qubits;
    S = {...s, raw: new Float64Array(dim), corr: new Float64Array(dim), total: 0,
         hits: [new Float64Array(dim), new Float64Array(dim)], used: [0, 0]};
    $('bob-session').innerText = `Image ${s.index}/${s.total}: ${s.side}x${s.side}, ${s.qubits} qubits, ${s.hops + 1} nodes, F=${s.fidelity}, ${s.shots} copies` + (s.task === 'edges' ? ' (edge detection)' : '');
    $('mit-cap').innerText = s.flip_q > 0 ? `inverts bit-flip q=${s.flip_q.toFixed(3)} (from F and hops)` : 'not needed (F = 1)';
});
socket.on('bob_batch', (d) => {
    if (role !== 'receiver' || !S || d.sid !== S.sid) return;
    const n = S.qubits, h = S.hops;
    if (d.format === 'edges') {
        for (const [dir, anc, pos] of d.copies) { S.used[dir] += 1; if (anc === 1) S.hits[dir][pos] += 1; }
        drawGray($('c-raw'), Array.from(S.hits[0], Math.sqrt), S.side, true);
        drawGray($('c-corr'), Array.from(S.hits[1], Math.sqrt), S.side, true);
    } else {
        for (const [raw, bits] of d.copies) {
            // Pauli-frame tracking: X correction of qubit i = XOR of the x bits of its h messages
            let xmask = 0;
            for (let i = 0; i < n; i++) {
                let x = 0;
                for (let j = 0; j < h; j++) x ^= bits.charCodeAt(2 * (i * h + j) + 1) - 48;
                xmask = (xmask << 1) | x;
            }
            S.raw[raw] += 1;
            S.corr[raw ^ xmask] += 1;
        }
        S.total = d.done;
        drawGray($('c-raw'), sqrtProb(S.raw), S.side, true);
        drawGray($('c-corr'), sqrtProb(S.corr), S.side, true);
        if (S.flip_q > 0) drawGray($('c-mit'), mitigate(S.corr, S.flip_q).map(Math.sqrt), S.side, true);
    }
    $('receiver-status').innerText = `${d.done} / ${S.shots} copies measured`;
});
socket.on('finished', (f) => {
    if (role === 'eve') { $('eve-stats').innerText += ` Done: ${f.shots} copies.`; return; }
    if (role === 'sender') { $('sender-status').innerText = `Finished: ${f.shots} copies, ${f.ebits} EPR pairs, ${f.classical_bits} classical bits (raw pixels would be ${f.classical_pixel_bits} bits).`; return; }
    if (role !== 'receiver' || !S || f.sid !== S.sid) return;
    $('receiver-status').innerText = `Done: ${f.shots} copies, ${f.ebits} EPR pairs consumed, ${f.classical_bits} correction bits received.`;
    const c = newCanvas();
    if (S.task === 'edges') {
        drawGray(c, Array.from(S.hits[0], (v, i) => Math.sqrt(v) + Math.sqrt(S.hits[1][i])), S.side, true);
    } else {
        drawGray(c, sqrtProb(S.corr), S.side, true);
        // Bob -> Alice: report what he rebuilt so Alice can verify it
        socket.emit('bob_result', {sid: S.sid, no_correction: sqrtProb(S.raw), raw: sqrtProb(S.corr),
                                   mitigated: S.flip_q > 0 ? mitigate(S.corr, S.flip_q).map(Math.sqrt) : null});
    }
    $('bob-history').appendChild(c);
});
function sqrtProb(counts) {
    const t = counts.reduce((a, b) => a + b, 0) || 1;
    return Array.from(counts, (c) => Math.sqrt(c / t));
}
// exact inverse of n independent bit-flip channels, then projection onto the simplex
function mitigate(counts, q) {
    const t = counts.reduce((a, b) => a + b, 0) || 1;
    const p = Array.from(counts, (c) => c / t);
    const n = Math.log2(p.length);
    for (let k = 0; k < n; k++) {
        const m = 1 << k;
        for (let i = 0; i < p.length; i++) {
            if (i & m) continue;
            const a = p[i], b = p[i | m];
            p[i] = ((1 - q) * a - q * b) / (1 - 2 * q);
            p[i | m] = ((1 - q) * b - q * a) / (1 - 2 * q);
        }
    }
    const u = [...p].sort((x, y) => y - x);
    let css = 0, theta = 0;
    for (let j = 0; j < u.length; j++) {
        css += u[j];
        const th = (css - 1) / (j + 1);
        if (u[j] - th > 0) theta = th;
    }
    return p.map((v) => Math.max(v - theta, 0));
}

/* --------------- wire inspector: audits every event this laptop receives --------------- */
const wire = {};
const FORBIDDEN = ['image', 'pixels', 'amplitudes', 'state', 'statevector', 'scrambled_state', 'norm',
                   'mitigated', 'label', 'name', 're', 'im', 'data'];
let violations = [];
function scanKeys(obj, path) {
    if (Array.isArray(obj)) { obj.forEach((v, i) => scanKeys(v, path)); return; }
    if (obj && typeof obj === 'object') {
        for (const k of Object.keys(obj)) {
            if (FORBIDDEN.includes(k)) violations.push(`${path}.${k}`);
            scanKeys(obj[k], `${path}.${k}`);
        }
    } else if (typeof obj === 'number' && !Number.isInteger(obj) && !path.endsWith('fidelity') && !path.endsWith('flip_q')) {
        violations.push(`${path} (non-integer number)`);
    }
}
function installWireInspector() {
    socket.onAny((event, ...args) => {
        const body = JSON.stringify(args);
        const w = wire[event] || (wire[event] = {n: 0, bytes: 0, fields: new Set()});
        w.n += 1; w.bytes += body.length;
        args.forEach((a) => { if (a && typeof a === 'object') Object.keys(a).forEach((k) => w.fields.add(k)); });
        args.forEach((a) => scanKeys(a, event));
        renderWire();
    });
}
function renderWire() {
    const tb = $('wire-table').querySelector('tbody'); tb.innerHTML = '';
    for (const [ev, w] of Object.entries(wire)) {
        tb.insertAdjacentHTML('beforeend', `<tr><td>${ev}</td><td>${w.n}</td><td>${w.bytes.toLocaleString()}</td><td>${[...w.fields].join(', ')}</td></tr>`);
    }
    const checks = [
        [violations.length === 0, `No pixel, amplitude, brightness or image-name field received` + (violations.length ? `: ${violations.slice(0, 3).join('; ')}` : '')],
        [!('alice_session' in wire) && !('verification' in wire), 'No Alice-only messages received'],
        [Object.keys(wire).every((e) => ['joined', 'session', 'bob_batch', 'finished'].includes(e)), 'Only protocol events received (session, bob_batch, finished)'],
    ];
    $('wire-checks').innerHTML = checks.map(([ok, t]) => `<li class="${ok ? 'ok' : 'bad'}">${t}</li>`).join('');
}

/* ============================ EVE ============================ */
let eveBits = [], eveOnes = 0, eveCount = 0;
socket.on('classical_bits', (d) => {
    if (role !== 'eve') return;
    eveBits = eveBits.concat(d.bits).slice(-4096);
    eveOnes += d.ones; eveCount += d.count;
    drawGray($('eve-canvas'), Array.from({length: 4096}, (_, i) => (eveBits[i] || 0) * 255), 64);
    $('eve-stats').innerText = `${eveCount} bits intercepted, fraction of ones = ${(eveOnes / eveCount).toFixed(4)} (0.5 = no information).`;
});
