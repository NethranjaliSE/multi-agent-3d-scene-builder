"use strict";
/* A small STL viewer in plain WebGL. The mat has one line every 10 mm. */
const Viewer = (() => {
  const canvas = document.getElementById("canvas");
  const numbers = document.getElementById("numbers");
  const gl = canvas.getContext("webgl", { antialias: true });
  const COLOURS = [[.62, .69, .67], [.96, .77, .22], [.91, .42, .32], [.45, .70, .93], [.76, .60, .88],
                   [.98, .62, .72], [.62, .85, .45], [.98, .60, .25], [.55, .88, .85]];
  const PLAIN = [.96, .77, .22];
  let parts = [], box = null, turn = -0.6, tilt = 0.5, distance = 260, centre = [0, 0, 20], mat = 60, matBuffer, matCount = 0;

  function program(vertex, fragment) {
    const p = gl.createProgram();
    for (const [kind, text] of [[gl.VERTEX_SHADER, vertex], [gl.FRAGMENT_SHADER, fragment]]) {
      const s = gl.createShader(kind);
      gl.shaderSource(s, text); gl.compileShader(s); gl.attachShader(p, s);
    }
    gl.linkProgram(p);
    return p;
  }
  let solid, line;
  if (gl) {
    solid = program(
      `attribute vec3 p; attribute vec3 n; uniform mat4 m; varying vec3 v; void main() { v = n; gl_Position = m * vec4(p, 1.); }`,
      `precision mediump float; varying vec3 v; uniform vec3 c; uniform vec3 l;
       void main() { vec3 n = normalize(v); float d = max(dot(n, l), 0.); float s = .5 + .5 * n.z;
         gl_FragColor = vec4(c * (.34 + .52 * d + .2 * s), 1.); }`);
    line = program(
      `attribute vec4 p; uniform mat4 m; varying float a; void main() { a = p.w; gl_Position = m * vec4(p.xyz, 1.); }`,
      `precision mediump float; varying float a; void main() { gl_FragColor = vec4(.85 * a, .9 * a, .66 * a, a); }`);
    gl.enable(gl.DEPTH_TEST);
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
  }

  function readStl(buffer) {
    const view = new DataView(buffer), count = view.getUint32(80, true);
    if (84 + count * 50 > buffer.byteLength) throw new Error("The STL file is not complete.");
    const data = new Float32Array(count * 18), lo = [1e9, 1e9, 1e9], hi = [-1e9, -1e9, -1e9];
    for (let i = 0; i < count; i++) {
      const at = 84 + i * 50, q = [];
      for (let k = 0; k < 9; k++) q.push(view.getFloat32(at + 12 + k * 4, true));
      const u = [q[3] - q[0], q[4] - q[1], q[5] - q[2]], w = [q[6] - q[0], q[7] - q[1], q[8] - q[2]];
      const n = [u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]];
      const len = Math.hypot(...n) || 1;
      for (let v = 0; v < 3; v++) for (let k = 0; k < 3; k++) {
        data[i * 18 + v * 6 + k] = q[v * 3 + k];
        data[i * 18 + v * 6 + 3 + k] = n[k] / len;
        lo[k] = Math.min(lo[k], q[v * 3 + k]); hi[k] = Math.max(hi[k], q[v * 3 + k]);
      }
    }
    return { data, count: count * 3, lo, hi };
  }

  function layMat() {
    const reach = box ? Math.max(Math.abs(box.lo[0]), Math.abs(box.hi[0]), Math.abs(box.lo[1]), Math.abs(box.hi[1])) : 50;
    mat = Math.ceil((reach + 15) / 20) * 20;
    const z = (box ? box.lo[2] : 0) - 0.15, lines = [];
    for (let i = -mat; i <= mat; i += 10) {
      const a = Math.abs(i) === mat ? 1 : i % 50 === 0 ? .7 : .3;
      lines.push(i, -mat, z, a, i, mat, z, a, -mat, i, z, a, mat, i, z, a);
    }
    matBuffer = matBuffer || gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, matBuffer);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(lines), gl.STATIC_DRAW);
    matCount = lines.length / 4;
    numbers.replaceChildren();
    for (let i = -mat; i <= mat; i += 20) {
      for (const at of [[i, -mat - 6, z], [mat + 7, i, z]]) {
        const s = document.createElement("span");
        s.textContent = i; s.at = at; numbers.append(s);
      }
    }
  }

  function matrix(width, height) {
    const ct = Math.cos(turn), st = Math.sin(turn), ci = Math.cos(tilt), si = Math.sin(tilt);
    const back = [st * ci, -ct * ci, si], right = [ct, st, 0], up = [-st * si, ct * si, ci];
    const eye = centre.map((c, i) => c + back[i] * distance);
    const f = 1 / Math.tan(.32), near = Math.max(1, distance / 50), far = distance * 6 + 500;
    const row = (v, s) => [v[0] * s, v[1] * s, v[2] * s, -(v[0] * eye[0] + v[1] * eye[1] + v[2] * eye[2]) * s];
    const x = row(right, f * height / width), y = row(up, f), z = row(back, 1);
    const a = (far + near) / (near - far), b = 2 * far * near / (near - far);
    const m = new Float32Array(16);
    for (let i = 0; i < 4; i++) { m[i * 4] = x[i]; m[i * 4 + 1] = y[i]; m[i * 4 + 2] = z[i] * a + (i === 3 ? b : 0); m[i * 4 + 3] = -z[i]; }
    const light = [0, 1, 2].map(i => back[i] * .55 + up[i] * .7 - right[i] * .45), len = Math.hypot(...light);
    return { m, light: light.map(v => v / len) };
  }

  let waiting = false;
  function draw() { if (!waiting) { waiting = true; requestAnimationFrame(() => { waiting = false; paint(); }); } }
  function paint() {
    if (!gl) return;
    const w = canvas.clientWidth, h = canvas.clientHeight, dpr = Math.min(devicePixelRatio || 1, 2);
    if (!w || !h) return;
    canvas.width = w * dpr; canvas.height = h * dpr;
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clearColor(28 / 255, 90 / 255, 76 / 255, 1);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    const { m, light } = matrix(w, h);
    gl.useProgram(solid);
    gl.uniformMatrix4fv(gl.getUniformLocation(solid, "m"), false, m);
    gl.uniform3fv(gl.getUniformLocation(solid, "l"), light);
    const p = gl.getAttribLocation(solid, "p"), n = gl.getAttribLocation(solid, "n");
    for (const part of parts) {
      gl.bindBuffer(gl.ARRAY_BUFFER, part.buffer);
      gl.enableVertexAttribArray(p); gl.enableVertexAttribArray(n);
      gl.vertexAttribPointer(p, 3, gl.FLOAT, false, 24, 0);
      gl.vertexAttribPointer(n, 3, gl.FLOAT, false, 24, 12);
      gl.uniform3fv(gl.getUniformLocation(solid, "c"), part.colour);
      gl.drawArrays(gl.TRIANGLES, 0, part.count);
    }
    gl.disableVertexAttribArray(p); gl.disableVertexAttribArray(n);
    gl.useProgram(line);
    gl.uniformMatrix4fv(gl.getUniformLocation(line, "m"), false, m);
    const q = gl.getAttribLocation(line, "p");
    gl.bindBuffer(gl.ARRAY_BUFFER, matBuffer);
    gl.enableVertexAttribArray(q);
    gl.vertexAttribPointer(q, 4, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.LINES, 0, matCount);
    gl.disableVertexAttribArray(q);
    for (const s of numbers.children) {
      const [x, y, z] = s.at, c = [0, 1, 3].map(k => m[k] * x + m[4 + k] * y + m[8 + k] * z + m[12 + k]);
      s.hidden = c[2] <= 0 || tilt < .08;
      s.style.left = `${(c[0] / c[2] + 1) / 2 * w}px`;
      s.style.top = `${(1 - c[1] / c[2]) / 2 * h}px`;
    }
  }

  function reset() {
    turn = 0.55; tilt = 0.48;
    const size = box ? Math.hypot(...box.hi.map((v, i) => v - box.lo[i])) : 110;
    distance = Math.max(size, 40) * 2.35 * Math.max(1, 1.15 * canvas.clientHeight / Math.max(canvas.clientWidth, 1));
    centre = box ? box.hi.map((v, i) => (v + box.lo[i]) / 2) : [0, 0, 0];
    draw();
  }

  async function load(files, keepView) {
    const loaded = await Promise.all(files.map(async f => {
      const reply = await fetch(f.url);
      if (!reply.ok) throw new Error("The scene file is not ready yet.");
      return readStl(await reply.arrayBuffer());
    }));
    show(loaded, keepView);
    return box ? box.hi.map((v, i) => v - box.lo[i]) : null;
  }
  function show(loaded, keepView) {
    if (!gl) return;
    parts.forEach(p => gl.deleteBuffer(p.buffer));
    box = loaded.length ? { lo: [0, 1, 2].map(i => Math.min(...loaded.map(s => s.lo[i]))), hi: [0, 1, 2].map(i => Math.max(...loaded.map(s => s.hi[i]))) } : null;
    parts = loaded.map((s, i) => {
      const buffer = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
      gl.bufferData(gl.ARRAY_BUFFER, s.data, gl.STATIC_DRAW);
      return { buffer, count: s.count, colour: loaded.length === 1 ? PLAIN : COLOURS[i % COLOURS.length] };
    });
    layMat();
    keepView ? draw() : reset();
  }

  const fingers = new Map();
  canvas.addEventListener("pointerdown", e => { canvas.setPointerCapture(e.pointerId); fingers.set(e.pointerId, [e.clientX, e.clientY]); });
  for (const end of ["pointerup", "pointercancel"]) canvas.addEventListener(end, e => fingers.delete(e.pointerId));
  canvas.addEventListener("pointermove", e => {
    const old = fingers.get(e.pointerId);
    if (!old) return;
    if (fingers.size === 2) {
      const other = [...fingers].find(([id]) => id !== e.pointerId)[1];
      zoom(Math.hypot(old[0] - other[0], old[1] - other[1]) / Math.max(1, Math.hypot(e.clientX - other[0], e.clientY - other[1])));
    } else rotate((e.clientX - old[0]) * -.008, (e.clientY - old[1]) * .008);
    fingers.set(e.pointerId, [e.clientX, e.clientY]);
  });
  const rotate = (a, b) => { turn += a; tilt = Math.min(1.55, Math.max(-.6, tilt + b)); draw(); };
  const zoom = f => { distance = Math.min(1500, Math.max(20, distance * f)); draw(); };
  canvas.addEventListener("wheel", e => { e.preventDefault(); zoom(Math.exp(e.deltaY * .001)); }, { passive: false });
  canvas.addEventListener("keydown", e => {
    const move = { ArrowLeft: [-.1, 0], ArrowRight: [.1, 0], ArrowUp: [0, .1], ArrowDown: [0, -.1] }[e.key];
    if (move) { e.preventDefault(); rotate(...move); }
    if (e.key === "+" || e.key === "=") zoom(.9);
    if (e.key === "-") zoom(1.1);
  });
  new ResizeObserver(draw).observe(canvas);
  if (gl) show([]);
  return { load, clear: () => show([]), reset, works: Boolean(gl) };
})();
