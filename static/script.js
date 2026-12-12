const socket = io();
let role = null;
const $ = (id) => document.getElementById(id);

/* ============================ common ============================ */
function setRole(r) {
    role = r;
    $('picker').classList.add('hidden');
    $('app').classList.remove('hidden');
    $('view-' + r).classList.remove('hidden');
    const badge = $('role-badge');
    badge.textContent = {sender: 'You are Alice', receiver: 'You are Bob', eve: 'You are Eve'}[r];
    badge.className = 'role-badge ' + r;
    socket.emit('join', {role: r});
    if (r === 'sender') initAlice();
    if (r === 'receiver') installWireInspector();
}
socket.on('connect', () => { if (role) socket.emit('join', {role}); });
socket.on('presence', (p) => {
    document.querySelectorAll('.pchip').forEach((c) => c.classList.toggle('on', (p[c.dataset.role] || 0) > 0));
});

function drawGray(canvas, values, n, normalise = false) {
    canvas.width = n; canvas.height = n;
    const ctx = canvas.getContext('2d');
    const im = ctx.createImageData(n, n);
    let mx = 255;
    if (normalise) { mx = 1e-12; for (const v of values) if (v > mx) mx = v; }
    for (let i = 0; i < n * n; i++) {
        const v = Math.max(0, Math.min(255, 255 * values[i] / mx));
        im.data[4 * i] = im.data[4 * i + 1] = im.data[4 * i + 2] = v; im.data[4 * i + 3] = 255;
    }
    ctx.putImageData(im, 0, 0);
}
const canvasOf = (values, n, normalise) => { const c = document.createElement('canvas'); drawGray(c, values, n, normalise); return c; };

/* ============================ ALICE ============================ */
let selected = null;
const aliceRows = {};

function renderPath() {
    const h = +$('hops').value;
    $('hops-out').textContent = h - 1;
    const nodes = ['Alice', ...Array.from({length: h - 1}, (_, i) => `R${i + 1}`), 'Bob'];
    $('netpath').innerHTML = nodes.map((n, i) => {
        const cls = i === 0 ? 'alice' : (i === nodes.length - 1 ? 'bob' : '');
        const node = `<div class="node ${cls}"><b>${n === 'Alice' ? 'A' : n === 'Bob' ? 'B' : n}</b>${n}</div>`;
        return i < nodes.length - 1 ? node + '<div class="link"></div>' : node;
    }).join('');
    $('path-label').textContent = `${nodes.length} nodes, ${h} EPR link${h > 1 ? 's' : ''}`;
}

async function initAlice() {
    $('hops').oninput = renderPath; renderPath();
    $('fidelity').oninput = () => { $('fid-out').textContent = (+$('fidelity').value).toFixed(2); };
    const info = await (await fetch('/api/info')).json();
    const urls = (info.addresses.length ? info.addresses : [location.hostname]).map((ip) => `http://${ip}:${info.port}`);
    $('urls').innerHTML = urls.map((u) => `<div class="url"><span>${u}</span><button class="btn" onclick="navigator.clipboard && navigator.clipboard.writeText('${u}')">Copy</button></div>`).join('');
    const items = await (await fetch('/api/gallery')).json();
    const g = $('gallery');
    for (const side of [16, 8, 4, 2]) {
        for (const it of items.filter((x) => x.side === side)) {
            const d = document.createElement('div');
            d.className = 'gitem';
            d.title = 'Source licence: ' + it.license;
            d.innerHTML = `<img src="/gallery/${it.id}.png" alt="${it.name}"><div class="gname">${it.name}</div><div class="gsize">${side}x${side} &middot; ${2 * Math.log2(side)} qubits</div>`;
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
    e.target.value = '';
});
socket.on('alice_session', (s) => {
    if (role !== 'sender') return;
    const tr = document.createElement('tr');
    tr.innerHTML = `<td><b>${s.label.split('/').pop()}</b><br><span class="muted small">${s.side}x${s.side}</span></td><td></td><td class="muted">waiting</td><td class="muted">waiting</td><td class="muted">-</td>`;
    tr.children[1].appendChild(canvasOf(s.image.flat(), s.side));
    $('verify-table').querySelector('tbody').prepend(tr);
    aliceRows[s.sid] = tr;
    $('netpath').classList.add('running');
    $('sender-status').textContent = `Teleporting ${s.label.split('/').pop()} (${s.index} of ${s.total})...`;
});
socket.on('progress', (d) => {
    if (role !== 'sender') return;
    $('alice-bar').style.width = `${100 * d.done / d.shots}%`;
    $('sender-status').textContent = `Copy ${d.done} of ${d.shots} teleported. Each copy is destroyed at Alice by her Bell measurement.`;
});
socket.on('verification', (v) => {
    const tr = aliceRows[v.sid]; if (!tr) return;
    ['no_correction', 'raw', 'mitigated'].forEach((k, j) => {
        const cell = tr.children[2 + j]; cell.innerHTML = ''; cell.classList.remove('muted');
        if (!v[k]) { cell.textContent = '-'; cell.classList.add('muted'); return; }
        cell.appendChild(canvasOf(v[k].image.flat(), v.side));
        const tier = v[k].psnr >= 20 ? 'good' : (v[k].psnr >= 15 ? 'mid' : 'bad');
        cell.insertAdjacentHTML('beforeend', `<span class="score ${tier}">${v[k].psnr} dB</span>` +
            (v[k].ssim !== null && v[k].ssim !== undefined ? `<br><span class="muted small">SSIM ${v[k].ssim}</span>` : ''));
    });
});
socket.on('error_msg', (d) => { if (role === 'sender') $('sender-status').textContent = 'Error: ' + d.error; });

/* ============================ BOB ============================ */
let S = null;
const bobTotals = {bits: 0, ones: 0};
socket.on('session', (s) => {
    if (role === 'eve') { eveBits = []; return; }
    if (role !== 'receiver') return;
    const dim = 1 << s.qubits;
    S = {...s, raw: new Float64Array(dim), corr: new Float64Array(dim), total: 0,
         hits: [new Float64Array(dim), new Float64Array(dim)], used: [0, 0]};
    const edges = s.task === 'edges';
    $('bob-title').textContent = `Image ${s.index} of ${s.total}`;
    $('bob-meta').textContent = `${s.side}x${s.side} · ${s.qubits} qubits · ${s.hops + 1} nodes · F = ${s.fidelity} · ${s.shots} copies`;
    $('t-raw').textContent = edges ? 'Horizontal edges' : 'Before key';
    $('s-raw').textContent = edges ? 'QHED on the teleported state' : 'detector clicks of Bob’s qubits, uncorrected';
    $('t-corr').textContent = edges ? 'Vertical edges' : 'After key';
    $('s-corr').textContent = edges ? 'QHED on the teleported state' : 'Bob’s rebuilt image';
    document.querySelector('.xor').classList.toggle('hidden', edges);
    $('mit-panel').classList.toggle('hidden', edges || !(s.flip_q > 0));
    $('mit-cap').textContent = `inverts bit-flip q = ${s.flip_q.toFixed(3)} (known from F and hops)`;
    $('bob-bar').style.width = '0%';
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
            for (const ch of bits) { bobTotals.bits += 1; bobTotals.ones += ch === '1'; }
            S.raw[raw] += 1;
            S.corr[raw ^ xmask] += 1;
        }
        drawGray($('c-raw'), sqrtProb(S.raw), S.side, true);
        drawGray($('c-corr'), sqrtProb(S.corr), S.side, true);
        if (S.flip_q > 0) drawGray($('c-mit'), mitigate(S.corr, S.flip_q).map(Math.sqrt), S.side, true);
    }
    S.total = d.done;
    $('bob-bar').style.width = `${100 * d.done / S.shots}%`;
    renderBobStats();
});
function renderBobStats() {
    const seen = S.raw.reduce((a, c) => a + (c > 0), 0);
    const stat = (v, l) => `<div class="stat"><b>${v}</b><span>${l}</span></div>`;
    $('bob-stats').innerHTML =
        stat(`${S.total.toLocaleString()} / ${S.shots.toLocaleString()}`, 'copies measured') +
        stat((S.total * S.qubits * S.hops).toLocaleString(), 'EPR pairs consumed') +
        stat(bobTotals.bits ? (bobTotals.ones / bobTotals.bits).toFixed(3) : '-', 'fraction of 1s in correction bits') +
        stat(S.task === 'edges' ? '-' : `${seen} / ${S.raw.length}`, 'distinct outcomes before key');
}
socket.on('finished', (f) => {
    if (role === 'eve') return;
    if (role === 'sender') {
        $('netpath').classList.remove('running');
        $('alice-bar').style.width = '100%';
        $('sender-status').textContent = `Done: ${f.shots.toLocaleString()} copies, ${f.ebits.toLocaleString()} EPR pairs, ${f.classical_bits.toLocaleString()} correction bits (the raw pixels would be ${f.classical_pixel_bits.toLocaleString()} bits).`;
        return;
    }
    if (role !== 'receiver' || !S || f.sid !== S.sid) return;
    let vals;
    if (S.task === 'edges') {
        vals = Array.from(S.hits[0], (v, i) => Math.sqrt(v) + Math.sqrt(S.hits[1][i]));
    } else {
        vals = sqrtProb(S.corr);
        // Bob -> Alice: report what he rebuilt so Alice can verify it
        socket.emit('bob_result', {sid: S.sid, no_correction: sqrtProb(S.raw), raw: vals,
                                   mitigated: S.flip_q > 0 ? mitigate(S.corr, S.flip_q).map(Math.sqrt) : null});
    }
    const c = canvasOf(vals, S.side, true);
    c.title = `image ${S.index}, ${S.side}x${S.side}`;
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
const violations = [];
function scanKeys(obj, path) {
    if (Array.isArray(obj)) { obj.forEach((v) => scanKeys(v, path)); return; }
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
        const w = wire[event] || (wire[event] = {n: 0, bytes: 0, fields: new Set()});
        w.n += 1; w.bytes += JSON.stringify(args).length;
        args.forEach((a) => { if (a && typeof a === 'object') Object.keys(a).forEach((k) => w.fields.add(k)); });
        args.forEach((a) => scanKeys(a, event));
        renderWire();
    });
    renderWire();
}
function renderWire() {
    $('wire-table').querySelector('tbody').innerHTML = Object.entries(wire).map(([ev, w]) =>
        `<tr><td><code>${ev}</code></td><td>${w.n.toLocaleString()}</td><td>${w.bytes.toLocaleString()}</td><td class="muted small">${[...w.fields].join(', ')}</td></tr>`).join('');
    const checks = [
        [violations.length === 0, 'No pixels, amplitudes, brightness or image names received' + (violations.length ? `: ${violations.slice(0, 3).join('; ')}` : '')],
        [!('alice_session' in wire) && !('verification' in wire) && !('progress' in wire), 'No Alice-only messages received'],
        [Object.keys(wire).every((e) => ['joined', 'presence', 'session', 'bob_batch', 'finished'].includes(e)), 'Only protocol events: session, bob_batch, finished, presence'],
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
    $('eve-frac').textContent = (eveOnes / eveCount).toFixed(4);
    $('eve-stats').textContent = `${eveCount.toLocaleString()} bits intercepted so far.`;
});

/* ============================ landing: boot screen + hero animation ============================ */
// Note: the landing page loads no gallery image, so Bob's laptop never fetches one.
function skipBoot() { $('boot').classList.add('gone'); sessionStorage.setItem('booted', '1'); }
(function boot() {
    if (sessionStorage.getItem('booted')) { $('boot').classList.add('hidden'); return; }
    const lines = ['> QIMTEL v1 // QUANTUM IMAGE TELEPORTATION', '> allocating qubit registers ......... OK',
                   '> distributing EPR pairs ............. OK', '> entanglement swapping ............... OK',
                   '> classical channel: correction bits only', '> SYS_TERMINAL: READY'];
    let i = 0;
    const t = setInterval(() => {
        $('boot-log').textContent += lines[i++] + '\n';
        if (i === lines.length) { clearInterval(t); setTimeout(skipBoot, 600); }
    }, 260);
})();
(function hero() {
    // 16x16 pixel |psi> glyph, drawn procedurally
    const rows = ['................', '.##..........##.', '.#.....##.....#.', '.#..#..##..#..#.', '.#..#..##..#..#.',
                  '.#..#..##..#..#.', '.#..#..##..#..#.', '.#...######...#.', '.#.....##.....#.', '.#.....##.....#.',
                  '.#.....##.....#.', '.#.....##.....#.', '.##....##....##.', '................', '................', '................'];
    const glyph = rows.join('').split('').map((c, i) => (c === '#' ? 240 : 25 + 20 * ((i * 7) % 3)));
    const order = Array.from({length: 256}, (_, i) => i).sort(() => Math.random() - 0.5);
    const A = $('hero-a'), B = $('hero-b');
    if (!A) return;
    let step = 0;
    setInterval(() => {
        const k = Math.min(256, Math.max(0, (step % 120) * 4 - 40));   // pixels already teleported
        const a = glyph.slice(), b = new Array(256).fill(0);
        for (let j = 0; j < 256; j++) {
            const p = order[j];
            if (j < k) { a[p] = Math.random() * 90; b[p] = glyph[p]; }     // Alice's copy destroyed, Bob's rebuilt
            else b[p] = Math.random() < 0.5 ? 0 : 60;                     // Bob still holds noise
        }
        drawGray(A, a, 16); drawGray(B, b, 16);
        step++;
    }, 50);
})();
