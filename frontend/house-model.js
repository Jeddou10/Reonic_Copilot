// A dependency-free WebGL architectural model of the visited house.
// Light surfaces and fine edges, an intro build-up, a Today/Proposed plan state,
// x-ray wall fading around the selected spot and a pulsing glow on areas that need attention.

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const mul = (a, s) => [a[0] * s, a[1] * s, a[2] * s];
const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const normalize = (v) => mul(v, 1 / (Math.hypot(...v) || 1));
const centroid = (points) => mul(points.reduce(add, [0, 0, 0]), 1 / points.length);
const seg = (t, a, b) => clamp((t - a) / (b - a), 0, 1);
const easeOut = (t) => 1 - Math.pow(1 - t, 3);
const easeInOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const easeOutBack = (t) => {
  const s = 0.9;
  return 1 + (s + 1) * Math.pow(t - 1, 3) + s * Math.pow(t - 1, 2);
};

// Highlight groups, keyed by the area icon names used in visit-data.js.
export const GROUPS = { roof: 1, meter: 2, heating: 3, fan: 4 };

// Animation roles for geometry; the vertex shader moves and fades each role.
const PART = { ground: 0, walls: 1, floors: 2, roof: 3, interior: 4, solar: 5, pump: 6, newMeter: 7, oldMeter: 8 };

const SECTION_CUT = 1.45;
const OPEN_CUT = 9.2; // just above the ridge: the whole cut animation is visible
const XRAY_RADIUS = 2.3;
const ROOF_SLOPE = Math.atan2(2.75 * Math.tan((42 * Math.PI) / 180), 2.75);
const ROOF_UP = [0, Math.cos(ROOF_SLOPE), Math.sin(ROOF_SLOPE)];

/* ---------- geometry ---------- */

const colors = {
  board: [0.95, 0.957, 0.975],
  wall: [0.992, 0.994, 1.0],
  roof: [0.84, 0.86, 0.9],
  glass: [0.76, 0.81, 0.91],
  door: [0.72, 0.75, 0.8],
  floor: [0.9, 0.91, 0.935],
  equipment: [0.965, 0.97, 0.98],
  aged: [0.86, 0.85, 0.82],
  fuse: [0.36, 0.38, 0.44],
  display: [0.2, 0.24, 0.3],
  metal: [0.68, 0.7, 0.76],
  pad: [0.87, 0.885, 0.91],
  solar: [0.15, 0.2, 0.4],
  tree: [0.76, 0.87, 0.83],
  trunk: [0.6, 0.63, 0.68],
};

function buildModel() {
  const tris = [];
  const lines = [];
  let part = PART.ground;
  let sequence = 0;
  const plain = { group: 0, clip: 1 };
  const ground = { group: 0, clip: 0 };

  function triangle(a, b, c, normal, color, meta) {
    for (const p of [a, b, c]) tris.push(...p, ...normal, ...color, meta.group, meta.clip, part, sequence);
  }
  // Fan-triangulates a convex polygon; when a solid centre is given the face is turned outward.
  function polygon(points, color, meta, center) {
    let ring = points;
    let normal = normalize(cross(sub(ring[1], ring[0]), sub(ring[2], ring[0])));
    if (center && dot(normal, sub(centroid(ring), center)) < 0) {
      ring = [...ring].reverse();
      normal = mul(normal, -1);
    }
    for (let i = 1; i < ring.length - 1; i++) triangle(ring[0], ring[i], ring[i + 1], normal, color, meta);
  }
  function line(a, b, meta) {
    lines.push(...a, meta.group, meta.clip, part, sequence, ...b, meta.group, meta.clip, part, sequence);
  }
  function loop(points, meta) {
    points.forEach((point, i) => line(point, points[(i + 1) % points.length], meta));
  }
  function prism(base, top, color, meta, { sideEdges = true } = {}) {
    const center = centroid([...base, ...top]);
    polygon(base, color, meta, center);
    polygon(top, color, meta, center);
    base.forEach((point, i) => {
      const next = (i + 1) % base.length;
      polygon([point, base[next], top[next], top[i]], color, meta, center);
      if (sideEdges) line(point, top[i], meta);
    });
    loop(base, meta);
    loop(top, meta);
  }
  function box(cx, cy, cz, w, h, d, color, meta = plain, { rx = 0 } = {}) {
    const place = ([x, y, z]) => {
      const ry = y * Math.cos(rx) - z * Math.sin(rx);
      const rz = y * Math.sin(rx) + z * Math.cos(rx);
      return [cx + x, cy + ry, cz + rz];
    };
    const outline = (y) => [[-w / 2, y, -d / 2], [w / 2, y, -d / 2], [w / 2, y, d / 2], [-w / 2, y, d / 2]].map(place);
    prism(outline(-h / 2), outline(h / 2), color, meta);
  }
  function cylinder(cx, y0, y1, cz, radius, color, meta, sides = 14) {
    const ring = (y) => Array.from({ length: sides }, (_, i) => {
      const angle = (i / sides) * Math.PI * 2;
      return [cx + radius * Math.cos(angle), y, cz + radius * Math.sin(angle)];
    });
    prism(ring(y0), ring(y1), color, meta, { sideEdges: false });
  }
  function dashed(a, b, meta, dash = 0.22) {
    const length = Math.hypot(...sub(b, a));
    const steps = Math.max(1, Math.floor(length / dash));
    for (let i = 0; i < steps; i += 2) {
      line(add(a, mul(sub(b, a), i / steps)), add(a, mul(sub(b, a), Math.min(i + 1, steps) / steps)), meta);
    }
  }
  function tree(x, z, height) {
    box(x, height * 0.2, z, 0.12, height * 0.4, 0.12, colors.trunk, ground);
    const sides = 7;
    const mid = height * 0.62;
    const ring = Array.from({ length: sides }, (_, i) => {
      const angle = (i / sides) * Math.PI * 2 + x;
      return [x + 0.82 * Math.cos(angle), mid, z + 0.82 * Math.sin(angle)];
    });
    const top = [x, height * 1.05, z];
    const bottom = [x, height * 0.3, z];
    const center = [x, mid, z];
    ring.forEach((point, i) => {
      const next = ring[(i + 1) % sides];
      polygon([point, next, top], colors.tree, ground, center);
      polygon([next, point, bottom], colors.tree, ground, center);
      line(point, next, ground);
      line(point, top, ground);
    });
  }

  const H = 5.4;
  const t = 0.22;
  const rise = 2.75 * Math.tan((42 * Math.PI) / 180);
  const ax0 = 3.5;
  const ax1 = 7.2;
  const az0 = -1.25;
  const az1 = 2.75;
  const ah = 3.1;
  const at = 0.2;
  const acx = (ax0 + ax1) / 2;
  const acz = (az0 + az1) / 2;
  const glass = (cx, cy, cz, w, h, d) => box(cx, cy, cz, w, h, d, colors.glass);

  // Ground: model board, path, and the marked heat pump spot.
  part = PART.ground;
  box(1.9, -0.18, 0.4, 17, 0.36, 11.6, colors.board, ground);
  for (let i = 0; i < 4; i++) box(0.75, 0.012, 3.35 + i * 0.62, 0.95, 0.024, 0.42, colors.pad, ground);
  const pumpSpot = { group: GROUPS.fan, clip: 0 };
  box(8.45, 0.05, 0.4, 1.0, 0.1, 1.5, colors.pad, pumpSpot);
  const footprint = [[7.55, 0.004, -0.55], [9.35, 0.004, -0.55], [9.35, 0.004, 1.35], [7.55, 0.004, 1.35]];
  footprint.forEach((point, i) => dashed(point, footprint[(i + 1) % 4], pumpSpot));
  dashed([7.55, 0.004, 0.35], [ax1, 0.004, 0.35], pumpSpot, 0.16);

  // Walls rise: main house, gables, openings, partition, annex.
  part = PART.walls;
  box(0, H / 2, 2.75 - t / 2, 7, H, t, colors.wall);
  box(0, H / 2, -2.75 + t / 2, 7, H, t, colors.wall);
  box(-3.5 + t / 2, H / 2, 0, t, H, 5.5 - 2 * t, colors.wall);
  box(3.5 - t / 2, H / 2, 0, t, H, 5.5 - 2 * t, colors.wall);
  for (const [x0, x1] of [[-3.5, -3.5 + t], [3.5 - t, 3.5]]) {
    const gable = (x) => [[x, H, -2.75], [x, H, 2.75], [x, H + rise, 0]];
    prism(gable(x0), gable(x1), colors.wall, plain);
  }
  glass(-1.95, 1.3, 2.64, 2.0, 1.9, t + 0.05);
  box(0.75, 1.15, 2.64, 1.0, 2.3, t + 0.05, colors.door);
  glass(2.35, 1.45, 2.64, 1.2, 1.3, t + 0.05);
  for (const x of [-2.3, 0, 2.3]) glass(x, 4.15, 2.64, 1.3, 1.5, t + 0.05);
  glass(-1.4, 1.3, -2.64, 2.6, 1.9, t + 0.05);
  for (const x of [-2.1, 1.9]) glass(x, 4.15, -2.64, 1.3, 1.5, t + 0.05);
  glass(-3.39, 1.35, 0.3, t + 0.05, 1.6, 1.8);
  glass(-3.39, 4.15, 0, t + 0.05, 1.5, 1.1);
  glass(-3.39, 6.25, 0, t + 0.05, 0.8, 0.6);
  glass(3.39, 4.15, -0.4, t + 0.05, 1.5, 1.1);
  glass(3.39, 6.25, 0, t + 0.05, 0.8, 0.6);
  box(0.4, 1.35, -0.85, 0.12, 2.7, 3.4, colors.wall);
  box(acx, ah / 2, az1 - at / 2, ax1 - ax0, ah, at, colors.wall);
  box(acx, ah / 2, az0 + at / 2, ax1 - ax0, ah, at, colors.wall);
  box(ax1 - at / 2, ah / 2, acz, at, ah, az1 - az0 - 2 * at, colors.wall);
  box(4.3, 1.1, az1 - at / 2, 0.95, 2.2, at + 0.05, colors.door);
  glass(5.95, 1.65, az1 - at / 2, 1.3, 1.0, at + 0.05);
  glass(ax1 - at / 2, 1.75, 0.35, at + 0.05, 0.9, 1.0);

  // Floors drop in.
  part = PART.floors;
  box(0, 0.03, 0, 7 - 2 * t, 0.06, 5.5 - 2 * t, colors.floor);
  box(0, 2.8, 0, 7 - 2 * t, 0.2, 5.5 - 2 * t, colors.wall);
  box(acx, 0.03, acz, ax1 - ax0 - at, 0.06, az1 - az0 - 2 * at, colors.floor);

  // Roof lands: main slabs with standing seams, annex flat roof.
  part = PART.roof;
  const roof = { group: GROUPS.roof, clip: 1 };
  const slabLength = Math.hypot(2.75, rise) + 0.32;
  const ridge = [0, H + rise, 0];
  for (const side of [1, -1]) {
    const down = [0, -Math.sin(ROOF_SLOPE), side * Math.cos(ROOF_SLOPE)];
    const up = [0, Math.cos(ROOF_SLOPE), side * Math.sin(ROOF_SLOPE)];
    const center = add(add(ridge, mul(down, slabLength / 2 - 0.04)), mul(up, 0.09));
    box(center[0], center[1], center[2], 7.36, 0.16, slabLength, colors.roof, roof, { rx: side * ROOF_SLOPE });
    const surface = (x, along) => add(add([x, ridge[1], 0], mul(down, along)), mul(up, 0.172));
    for (let x = -3.3; x <= 3.31; x += 0.55) line(surface(x, 0.12), surface(x, slabLength - 0.1), roof);
  }
  box(acx, ah + 0.08, acz, ax1 - ax0 + 0.2, 0.16, az1 - az0 + 0.2, colors.roof);

  // Interior fittings and existing equipment fade in.
  part = PART.interior;
  for (let step = 0; step < 8; step++) {
    const height = 0.34 * (step + 1);
    box(-3.1 + step * 0.3 + 0.15, height / 2, -2.05, 0.3, height, 0.9, colors.wall);
  }
  const heating = { group: GROUPS.heating, clip: 0 };
  box(5.0, 1.6, az0 + at + 0.2, 0.55, 0.85, 0.4, colors.equipment, heating);
  for (const x of [4.86, 5.0, 5.14]) box(x, 0.78, az0 + at + 0.12, 0.045, 0.8, 0.045, colors.metal, heating);
  box(5.62, 0.42, az0 + at + 0.12, 1.2, 0.045, 0.045, colors.metal, heating);
  cylinder(6.38, 0.06, 1.7, -0.45, 0.36, colors.equipment, heating);
  tree(-5.3, -3.4, 3.4);
  tree(-4.3, -4.6, 2.7);
  tree(9.3, -3.7, 3.0);
  tree(-5.6, 3.9, 2.4);

  // Meter cabinet today: older, smaller, exposed fuses.
  const meter = { group: GROUPS.meter, clip: 0 };
  part = PART.oldMeter;
  box(3.66, 1.3, 0.85, 0.32, 1.45, 0.95, colors.aged, meter);
  for (const z of [0.6, 0.85, 1.1]) box(3.83, 1.6, z, 0.03, 0.12, 0.12, colors.fuse, meter);
  loop([[3.83, 0.72, 0.43], [3.83, 0.72, 1.27], [3.83, 1.4, 1.27], [3.83, 1.4, 0.43]], meter);
  box(3.6, 2.4, 0.85, 0.07, 0.75, 0.07, colors.metal, meter);

  // Meter cabinet proposed: a larger, clean replacement with a smart meter display.
  part = PART.newMeter;
  box(3.7, 1.38, 0.85, 0.4, 1.75, 1.15, colors.equipment, meter);
  box(3.91, 1.78, 0.85, 0.02, 0.22, 0.5, colors.display, meter);
  loop([[3.91, 0.62, 0.34], [3.91, 0.62, 1.36], [3.91, 1.6, 1.36], [3.91, 1.6, 0.34]], meter);
  line([3.91, 1.1, 0.34], [3.91, 1.1, 1.36], meter);
  box(3.6, 2.55, 0.85, 0.07, 0.6, 0.07, colors.metal, meter);

  // Proposed solar: three rows of panels on the south roof, animated row by row from the eave.
  part = PART.solar;
  const solar = { group: 0, clip: 1 };
  const down = [0, -Math.sin(ROOF_SLOPE), Math.cos(ROOF_SLOPE)];
  const rows = [3.22, 2.06, 0.9];
  rows.forEach((along, row) => {
    sequence = row * 0.3;
    for (let column = 0; column < 6; column++) {
      const x = -2.55 + column * 1.02;
      const center = add(add([x, ridge[1], 0], mul(down, along)), mul(ROOF_UP, 0.2));
      box(center[0], center[1], center[2], 0.96, 0.05, 1.1, colors.solar, solar, { rx: ROOF_SLOPE });
      const face = (dx, dz) => add(add(center, mul(down, dz)), add([dx, 0, 0], mul(ROOF_UP, 0.027)));
      line(face(0, -0.55), face(0, 0.55), solar);
      line(face(-0.48, 0), face(0.48, 0), solar);
    }
  });
  sequence = 0;

  // Proposed heat pump: translucent unit, fan grille and a dashed range ring.
  part = PART.pump;
  const pump = { group: GROUPS.fan, clip: 0 };
  box(8.45, 0.55, 0.4, 0.46, 0.9, 1.15, colors.equipment, pump);
  const fan = Array.from({ length: 18 }, (_, i) => {
    const angle = (i / 18) * Math.PI * 2;
    return [8.685, 0.58 + 0.3 * Math.sin(angle), 0.48 + 0.3 * Math.cos(angle)];
  });
  loop(fan, pump);
  line([8.685, 0.28, 0.48], [8.685, 0.88, 0.48], pump);
  line([8.685, 0.58, 0.18], [8.685, 0.58, 0.78], pump);
  const ring = Array.from({ length: 48 }, (_, i) => {
    const angle = (i / 48) * Math.PI * 2;
    return [8.45 + 2.3 * Math.cos(angle), 0.012, 0.4 + 2.3 * Math.sin(angle)];
  });
  for (let i = 0; i < ring.length; i += 2) line(ring[i], ring[i + 1], pump);

  return { tris: new Float32Array(tris), lines: new Float32Array(lines) };
}

/* ---------- matrices ---------- */

function perspective(fovy, aspect, near, far) {
  const f = 1 / Math.tan(fovy / 2);
  const out = new Float32Array(16);
  out[0] = f / aspect;
  out[5] = f;
  out[10] = (far + near) / (near - far);
  out[11] = -1;
  out[14] = (2 * far * near) / (near - far);
  return out;
}

function lookAt(eye, target) {
  const z = normalize(sub(eye, target));
  const x = normalize(cross([0, 1, 0], z));
  const y = cross(z, x);
  return new Float32Array([
    x[0], y[0], z[0], 0, x[1], y[1], z[1], 0, x[2], y[2], z[2], 0,
    -dot(x, eye), -dot(y, eye), -dot(z, eye), 1,
  ]);
}

function multiply(a, b) {
  const out = new Float32Array(16);
  for (let c = 0; c < 4; c++) {
    for (let r = 0; r < 4; r++) {
      let sum = 0;
      for (let k = 0; k < 4; k++) sum += a[k * 4 + r] * b[c * 4 + k];
      out[c * 4 + r] = sum;
    }
  }
  return out;
}

function project(m, [x, y, z]) {
  const w = m[3] * x + m[7] * y + m[11] * z + m[15];
  return {
    x: (m[0] * x + m[4] * y + m[8] * z + m[12]) / w,
    y: (m[1] * x + m[5] * y + m[9] * z + m[13]) / w,
    w,
  };
}

/* ---------- shaders ---------- */

const vertexShader = `
  attribute vec3 position;
  attribute vec3 normal;
  attribute vec3 color;
  attribute vec2 meta;
  attribute vec2 anim;
  uniform mat4 viewProjection;
  uniform vec4 intro;
  uniform float interior;
  uniform float proposed;
  uniform vec3 roofUp;
  varying vec3 vNormal;
  varying vec3 vColor;
  varying vec3 vPosition;
  varying vec2 vMeta;
  varying float vPart;
  varying float vVis;
  void main() {
    vec3 p = position;
    float part = anim.x;
    float vis = 1.0;
    if (part < 0.5) {
      vis = intro.x;
    } else if (part < 1.5) {
      p.y *= max(intro.y, 0.002);
      vis = step(0.003, intro.y);
    } else if (part < 2.5) {
      p.y += (1.0 - intro.z) * 2.6;
      vis = intro.z;
    } else if (part < 3.5) {
      p.y += (1.0 - intro.w) * 3.6;
      vis = clamp(intro.w * 3.0, 0.0, 1.0);
    } else if (part < 4.5) {
      vis = interior;
    } else if (part < 5.5) {
      float t = clamp(proposed * 1.6 - anim.y, 0.0, 1.0);
      t = t * t * (3.0 - 2.0 * t);
      p += roofUp * (1.0 - t) * 1.4;
      vis = t;
    } else if (part < 6.5) {
      p.y = mix(min(p.y, 0.1), p.y, proposed);
      vis = proposed;
    } else if (part < 7.5) {
      vis = proposed;
    } else {
      vis = 1.0 - proposed;
    }
    vNormal = normal;
    vColor = color;
    vPosition = p;
    vMeta = meta;
    vPart = part;
    vVis = vis;
    gl_Position = viewProjection * vec4(p, 1.0);
  }
`;

const fragmentCommon = `
  precision mediump float;
  uniform float cut;
  uniform vec4 xray;
  uniform float xrayAmount;
  uniform vec3 eye;
  uniform float selected;
  uniform float hovered;
  uniform vec4 attention;
  uniform float pulse;
  varying vec3 vPosition;
  varying vec2 vMeta;
  varying float vPart;
  varying float vVis;
  bool clipped() { return vMeta.y > 0.5 && vPosition.y > cut; }
  float isPart(float id) { return 1.0 - step(0.5, abs(vPart - id)); }
  float isGroup(float id) { return step(0.5, vMeta.x) * (1.0 - step(0.1, abs(vMeta.x - id))); }
  float surfaceAlpha() {
    float a = vVis;
    if (vPart > 0.5 && vPart < 3.5 && xrayAmount > 0.001) {
      // Porthole: fade only what sits between the camera and the selected spot.
      vec3 toTarget = xray.xyz - eye;
      float reach = length(toTarget);
      vec3 dir = toTarget / reach;
      float along = dot(vPosition - eye, dir);
      float radial = distance(vPosition, eye + dir * along);
      float inside = (1.0 - smoothstep(xray.w * 0.6, xray.w, radial)) * (1.0 - smoothstep(reach - 1.0, reach - 0.45, along));
      a *= mix(1.0, 0.1, xrayAmount * inside);
    }
    return a * mix(1.0, 0.5, isPart(6.0));
  }
  float attentionGlow() {
    float flagged = dot(attention, vec4(isGroup(1.0), isGroup(2.0), isGroup(3.0), isGroup(4.0)));
    return flagged * (1.0 - isGroup(selected)) * (1.0 - isPart(6.0));
  }
`;

const surfaceShader = `${fragmentCommon}
  uniform float pass;
  varying vec3 vNormal;
  varying vec3 vColor;
  void main() {
    if (clipped()) discard;
    float a = surfaceAlpha();
    if (a < 0.01) discard;
    float translucent = 1.0 - step(0.995, a);
    if (pass < 0.5 && translucent > 0.5) discard;
    if (pass > 0.5 && translucent < 0.5) discard;
    if (!gl_FrontFacing) {
      if (translucent > 0.5) discard;
      gl_FragColor = vec4(0.06, 0.09, 0.16, 1.0);
      return;
    }
    vec3 n = normalize(vNormal);
    vec3 sun = normalize(vec3(0.55, 0.9, 0.7));
    float sky = mix(0.84, 1.0, n.y * 0.5 + 0.5);
    float light = sky * 0.9 + max(dot(n, sun), 0.0) * 0.16;
    float occlusion = mix(0.9, 1.0, smoothstep(0.0, 0.9, vPosition.y));
    float sel = isGroup(selected);
    float hov = isGroup(hovered);
    // Accent only for the selected area; hover just lightens the surface.
    vec3 base = mix(vColor, vec3(0.6, 0.58, 1.0), sel * 0.7);
    base = mix(base, vec3(1.0), hov * (1.0 - sel) * 0.35);
    float glow = attentionGlow();
    vec3 amber = vec3(1.0, 0.7, 0.25);
    base = mix(base, amber, glow * (0.16 + 0.26 * pulse));
    vec3 lit = base * light * occlusion + amber * glow * 0.1 * pulse;
    float ghost = isPart(6.0);
    lit = mix(lit, vec3(0.9, 0.91, 0.93) + vec3(0.05) * pulse, ghost * 0.6);
    gl_FragColor = vec4(min(lit, vec3(1.0)), a);
  }
`;

const edgeShader = `${fragmentCommon}
  void main() {
    if (clipped()) discard;
    float a = surfaceAlpha();
    if (a < 0.01) discard;
    float sel = isGroup(selected);
    float hov = isGroup(hovered) * (1.0 - sel);
    float emphasis = max(sel, hov * 0.6);
    float ghost = isPart(6.0);
    float glow = attentionGlow();
    vec3 color = mix(vec3(0.45, 0.49, 0.58), vec3(0.31, 0.27, 0.9), sel);
    color = mix(color, vec3(0.12, 0.15, 0.22), hov * 0.8);
    color = mix(color, vec3(0.85, 0.5, 0.05), glow * (0.4 + 0.5 * pulse));
    color = mix(color, vec3(0.2, 0.24, 0.32), ghost);
    float alpha = mix(0.5, 1.0, max(max(emphasis, ghost), glow * 0.7));
    gl_FragColor = vec4(color, alpha * mix(a, vVis, ghost));
  }
`;

const pickShader = `${fragmentCommon}
  void main() {
    if (clipped()) discard;
    if (surfaceAlpha() < 0.3) discard;
    gl_FragColor = vec4(vMeta.x / 255.0, 0.0, 0.0, 1.0);
  }
`;

const shadowVertex = `
  attribute vec2 corner;
  uniform mat4 viewProjection;
  varying vec2 vGround;
  void main() {
    vGround = corner;
    gl_Position = viewProjection * vec4(corner.x, 0.003, corner.y, 1.0);
  }
`;

const shadowFragment = `
  precision mediump float;
  uniform float shadow;
  varying vec2 vGround;
  float box(vec2 p, vec2 center, vec2 extent) {
    vec2 d = abs(p - center) - extent;
    return length(max(d, 0.0)) + min(max(d.x, d.y), 0.0);
  }
  void main() {
    vec2 p = vGround + vec2(0.45, 0.45);
    float d = min(box(p, vec2(0.0, 0.0), vec2(3.5, 2.75)), box(p, vec2(5.35, 0.75), vec2(1.85, 2.0)));
    float shade = 1.0 - smoothstep(-0.4, 1.9, d);
    gl_FragColor = vec4(0.12, 0.14, 0.35, shade * 0.16 * shadow);
  }
`;

/* ---------- renderer ---------- */

const UNIFORMS = {
  viewProjection: 'm4', cut: 'f', selected: 'f', hovered: 'f', intro: 'v4', interior: 'f', proposed: 'f',
  roofUp: 'v3', eye: 'v3', xray: 'v4', xrayAmount: 'f', attention: 'v4', pulse: 'f', pass: 'f', shadow: 'f',
};
const ATTRIBUTES = ['position', 'normal', 'color', 'meta', 'anim'];

function createRenderer(canvas) {
  const gl = canvas.getContext('webgl', { antialias: true, alpha: true, premultipliedAlpha: false });
  if (!gl) return null;

  function compile(type, source) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader));
    return shader;
  }
  function program(vertex, fragment) {
    const linked = gl.createProgram();
    gl.attachShader(linked, compile(gl.VERTEX_SHADER, vertex));
    gl.attachShader(linked, compile(gl.FRAGMENT_SHADER, fragment));
    // Fixed attribute slots keep buffer bindings valid across programs.
    ATTRIBUTES.forEach((name, index) => gl.bindAttribLocation(linked, index, name));
    gl.bindAttribLocation(linked, 0, 'corner');
    gl.linkProgram(linked);
    if (!gl.getProgramParameter(linked, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(linked));
    const uniforms = {};
    for (const name of Object.keys(UNIFORMS)) {
      const location = gl.getUniformLocation(linked, name);
      if (location) uniforms[name] = location;
    }
    return { linked, uniforms };
  }

  const surfaces = program(vertexShader, surfaceShader);
  const edges = program(vertexShader, edgeShader);
  const picker = program(vertexShader, pickShader);
  const shadow = program(shadowVertex, shadowFragment);

  const model = buildModel();
  const triangleBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, triangleBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, model.tris, gl.STATIC_DRAW);
  const lineBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, lineBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, model.lines, gl.STATIC_DRAW);
  const shadowBuffer = gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER, shadowBuffer);
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-6, -5, 11, -5, 11, 6, -6, -5, 11, 6, -6, 6]), gl.STATIC_DRAW);

  const triangleCount = model.tris.length / 13;
  const lineCount = model.lines.length / 7;

  function bindTriangles() {
    gl.bindBuffer(gl.ARRAY_BUFFER, triangleBuffer);
    [[3, 0], [3, 3], [3, 6], [2, 9], [2, 11]].forEach(([size, offset], index) => {
      gl.enableVertexAttribArray(index);
      gl.vertexAttribPointer(index, size, gl.FLOAT, false, 52, offset * 4);
    });
  }
  function bindLines() {
    gl.bindBuffer(gl.ARRAY_BUFFER, lineBuffer);
    for (const index of [1, 2]) {
      gl.disableVertexAttribArray(index);
      gl.vertexAttrib3f(index, 0, 1, 0);
    }
    for (const [index, size, offset] of [[0, 3, 0], [3, 2, 3], [4, 2, 5]]) {
      gl.enableVertexAttribArray(index);
      gl.vertexAttribPointer(index, size, gl.FLOAT, false, 28, offset * 4);
    }
  }
  function use(target, state) {
    gl.useProgram(target.linked);
    for (const [name, location] of Object.entries(target.uniforms)) {
      const value = state[name];
      const type = UNIFORMS[name];
      if (type === 'm4') gl.uniformMatrix4fv(location, false, value);
      else if (type === 'v4') gl.uniform4fv(location, value);
      else if (type === 'v3') gl.uniform3fv(location, value);
      else gl.uniform1f(location, value);
    }
  }
  function resize() {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    const width = Math.max(1, Math.round(canvas.clientWidth * ratio));
    const height = Math.max(1, Math.round(canvas.clientHeight * ratio));
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width;
      canvas.height = height;
    }
    return ratio;
  }

  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  gl.clearColor(0, 0, 0, 0);

  function draw(state) {
    resize();
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);

    // Opaque surfaces
    gl.enable(gl.POLYGON_OFFSET_FILL);
    gl.polygonOffset(1, 1);
    use(surfaces, { ...state, pass: 0 });
    bindTriangles();
    gl.drawArrays(gl.TRIANGLES, 0, triangleCount);

    // Contact shadow, then translucent surfaces (x-ray walls, fading parts, proposed heat pump)
    gl.depthMask(false);
    use(shadow, state);
    gl.bindBuffer(gl.ARRAY_BUFFER, shadowBuffer);
    for (const index of [1, 2, 3, 4]) gl.disableVertexAttribArray(index);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.drawArrays(gl.TRIANGLES, 0, 6);

    use(surfaces, { ...state, pass: 1 });
    bindTriangles();
    gl.drawArrays(gl.TRIANGLES, 0, triangleCount);
    gl.disable(gl.POLYGON_OFFSET_FILL);

    use(edges, state);
    bindLines();
    gl.drawArrays(gl.LINES, 0, lineCount);
    gl.depthMask(true);
  }

  let pickTarget;
  function pick(state, x, y) {
    const ratio = resize();
    if (!pickTarget || pickTarget.width !== canvas.width || pickTarget.height !== canvas.height) {
      if (pickTarget) {
        gl.deleteFramebuffer(pickTarget.framebuffer);
        gl.deleteTexture(pickTarget.texture);
        gl.deleteRenderbuffer(pickTarget.depth);
      }
      const texture = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, texture);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, canvas.width, canvas.height, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.NEAREST);
      const depth = gl.createRenderbuffer();
      gl.bindRenderbuffer(gl.RENDERBUFFER, depth);
      gl.renderbufferStorage(gl.RENDERBUFFER, gl.DEPTH_COMPONENT16, canvas.width, canvas.height);
      const framebuffer = gl.createFramebuffer();
      gl.bindFramebuffer(gl.FRAMEBUFFER, framebuffer);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
      gl.framebufferRenderbuffer(gl.FRAMEBUFFER, gl.DEPTH_ATTACHMENT, gl.RENDERBUFFER, depth);
      pickTarget = { framebuffer, texture, depth, width: canvas.width, height: canvas.height };
    }
    const px = clamp(Math.round(x * ratio), 0, canvas.width - 1);
    const py = clamp(Math.round(canvas.height - y * ratio), 0, canvas.height - 1);
    gl.bindFramebuffer(gl.FRAMEBUFFER, pickTarget.framebuffer);
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.enable(gl.SCISSOR_TEST);
    gl.scissor(px, py, 1, 1);
    gl.disable(gl.BLEND);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    use(picker, state);
    bindTriangles();
    gl.drawArrays(gl.TRIANGLES, 0, triangleCount);
    const pixel = new Uint8Array(4);
    gl.readPixels(px, py, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, pixel);
    gl.disable(gl.SCISSOR_TEST);
    gl.enable(gl.BLEND);
    gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    return pixel[0];
  }

  return { draw, pick };
}

/* ---------- camera, animation and interaction ---------- */

const HOME = { yaw: 0.62, pitch: 0.42, distance: 29, target: [1.9, 2.0, 0.3] };
// One still frame of the house, for visit cards: no interaction, no animation. The plan
// ("proposed") shows the PV panels and heat pump; `attention` lists the area icons that glow.
let snapshotTarget;
export function renderHouseSnapshot({ width = 320, height = 220, yaw = HOME.yaw, proposed = 0, attention = [] } = {}) {
  if (!snapshotTarget) {
    const canvas = document.createElement('canvas');
    canvas.setAttribute('aria-hidden', 'true');
    // The renderer sizes itself from the canvas's CSS box, so it must be in the page.
    Object.assign(canvas.style, { position: 'fixed', left: '-10000px', top: '0', pointerEvents: 'none' });
    document.body.append(canvas);
    let renderer = null;
    try {
      renderer = createRenderer(canvas);
    } catch (error) {
      console.error('Unable to render the house snapshot', error);
    }
    snapshotTarget = { canvas, renderer };
  }
  const { canvas, renderer } = snapshotTarget;
  if (!renderer) return null;
  canvas.style.width = `${width}px`;
  canvas.style.height = `${height}px`;
  const aspect = width / height;
  const pitch = HOME.pitch;
  const distance = HOME.distance * Math.pow(Math.max(1, 1.3 / aspect), 0.8);
  const offset = [Math.sin(yaw) * Math.cos(pitch), Math.sin(pitch), Math.cos(yaw) * Math.cos(pitch)];
  const eye = add(HOME.target, mul(offset, distance));
  const flags = [0, 0, 0, 0];
  for (const icon of attention) if (GROUPS[icon]) flags[GROUPS[icon] - 1] = 1;
  renderer.draw({
    viewProjection: multiply(perspective((30 * Math.PI) / 180, aspect, 0.5, 120), lookAt(eye, HOME.target)),
    cut: OPEN_CUT, selected: 0, hovered: 0, intro: [1, 1, 1, 1], interior: 1, proposed,
    roofUp: ROOF_UP, eye, xray: [0, 0, 0, XRAY_RADIUS], xrayAmount: 0, attention: flags, pulse: 0.75, shadow: 1,
  });
  // Read in the same task as the draw, before the frame is presented and cleared.
  return canvas.toDataURL('image/png');
}

const INTRO_SECONDS = 2.1;
const PINS_AT = 1.85;
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
const shortestAngle = (from, to) => from + Math.atan2(Math.sin(to - from), Math.cos(to - from));

export function mountHouse({ stage, areas, pins, onPick, onHover, attention = [] }) {
  const canvas = stage.querySelector('canvas');
  const modeButtons = [...stage.querySelectorAll('[data-view]')];
  const planButtons = [...stage.querySelectorAll('[data-plan]')];
  const zoomButtons = [...stage.querySelectorAll('[data-zoom]')];
  const resetButton = stage.querySelector('[data-reset]');
  const hint = stage.querySelector('.stage-hint');
  const isMac = /Mac|iPhone|iPad/.test(navigator.platform);

  let renderer;
  try {
    renderer = createRenderer(canvas);
  } catch (error) {
    console.error('Unable to render the house model', error);
  }
  const fail = () => {
    stage.classList.add('is-unavailable');
    stage.classList.remove('is-loading', 'is-intro');
    for (const pin of pins) pin.hidden = true;
    for (const button of [...modeButtons, ...planButtons, ...zoomButtons, resetButton]) button.disabled = true;
  };
  const inert = { focus() {}, overview() {}, setSelected() {}, setHovered() {}, setAttention() {} };
  if (!renderer) {
    fail();
    return inert;
  }

  const groupOf = areas.map((area) => GROUPS[area.icon] ?? 0);
  const attentionFlags = [0, 0, 0, 0];
  let hasAttention = false;
  function applyAttention(list) {
    attentionFlags.fill(0);
    areas.forEach((area, index) => {
      if (list[index] && groupOf[index]) attentionFlags[groupOf[index] - 1] = 1;
    });
    hasAttention = attentionFlags.some(Boolean);
  }
  applyAttention(attention);

  const goal = { ...HOME, target: [...HOME.target], cut: OPEN_CUT, proposed: 0, xray: [0, 0, 0], xrayAmount: 0 };
  const view = { ...goal, target: [...goal.target], xray: [...goal.xray] };
  let mode = 'exterior';
  let selected = 0;
  let hovered = 0;
  let xrayArea = null;
  let frame = 0;
  let last = 0;
  let lastDraw = 0;
  let alive = true;
  let onScreen = true;
  let viewProjection;
  let eye;
  let pulse = 0.6;
  let introValues = [1, 1, 1, 1];
  let interior = 1;
  let intro = reducedMotion.matches ? null : { start: 0, pins: false };
  if (intro) stage.classList.add('is-intro');

  function aspectDistance() {
    const aspect = canvas.clientWidth / Math.max(1, canvas.clientHeight);
    return Math.pow(Math.max(1, 1.3 / aspect), 0.8);
  }
  function camera() {
    const offset = [Math.sin(view.yaw) * Math.cos(view.pitch), Math.sin(view.pitch), Math.cos(view.yaw) * Math.cos(view.pitch)];
    eye = add(view.target, mul(offset, view.distance * aspectDistance()));
    const aspect = canvas.clientWidth / Math.max(1, canvas.clientHeight);
    viewProjection = multiply(perspective((30 * Math.PI) / 180, aspect, 0.5, 120), lookAt(eye, view.target));
    return {
      viewProjection,
      cut: view.cut,
      selected,
      hovered,
      intro: introValues,
      interior,
      proposed: view.proposed,
      roofUp: ROOF_UP,
      eye,
      xray: [...view.xray, XRAY_RADIUS],
      xrayAmount: view.xrayAmount,
      attention: attentionFlags,
      pulse,
      shadow: introValues[1],
    };
  }
  function placePins() {
    areas.forEach((area, index) => {
      const pin = pins[index];
      const indoor = area.indoorPoint && (mode === 'section' || xrayArea === index);
      const point = indoor ? area.indoorPoint : area.point;
      if (mode === 'section' && area.view === 'exterior') {
        pin.hidden = true;
        return;
      }
      const p = project(viewProjection, point);
      const visible = p.w > 0 && Math.abs(p.x) < 1.04 && Math.abs(p.y) < 1.04;
      pin.hidden = !visible;
      if (!visible) return;
      pin.style.setProperty('--x', `${(p.x * 0.5 + 0.5) * 100}%`);
      pin.style.setProperty('--y', `${(0.5 - p.y * 0.5) * 100}%`);
      const facing = indoor ? null : area.facing;
      pin.toggleAttribute('data-behind', Boolean(facing) && dot(facing, sub(eye, point)) < 0);
    });
  }

  function revealPins(animated) {
    stage.classList.remove('is-intro');
    if (!animated) return;
    stage.classList.add('pins-entering');
    setTimeout(() => stage.classList.remove('pins-entering'), 900);
  }
  function finishIntro() {
    if (!intro) return;
    if (!intro.pins) revealPins(false);
    intro = null;
    introValues = [1, 1, 1, 1];
    interior = 1;
  }
  // The build-up: ground fades in, walls rise, floors drop, roof lands, camera half-orbits.
  function runIntro(time) {
    if (!intro.start) intro.start = time;
    const t = (time - intro.start) / 1000;
    introValues = [
      easeOut(seg(t, 0, 0.35)),
      easeOut(seg(t, 0.2, 1.0)),
      easeOut(seg(t, 0.75, 1.35)),
      easeOutBack(seg(t, 1.15, 1.9)),
    ];
    interior = seg(t, 1.0, 1.5);
    const orbit = 1 - easeInOut(seg(t, 0, INTRO_SECONDS));
    view.yaw = goal.yaw - Math.PI * orbit;
    view.pitch = goal.pitch + 0.22 * orbit;
    view.distance = goal.distance + 9 * orbit;
    if (t >= PINS_AT && !intro.pins) {
      intro.pins = true;
      revealPins(true);
    }
    if (t >= INTRO_SECONDS) finishIntro();
  }

  function step(time) {
    frame = 0;
    if (!alive) return;
    const dt = last ? Math.min(250, time - last) : 16;
    last = time;
    const snap = reducedMotion.matches;
    const pulsing = hasAttention && !snap && onScreen && !document.hidden;

    if (intro) {
      runIntro(time);
    } else {
      const k = snap ? 1 : 1 - Math.exp(-dt / 110);
      goal.yaw = shortestAngle(view.yaw, goal.yaw);
      view.yaw += (goal.yaw - view.yaw) * k;
      view.pitch += (goal.pitch - view.pitch) * k;
      view.distance += (goal.distance - view.distance) * k;
      view.target = view.target.map((value, i) => value + (goal.target[i] - value) * k);
    }
    const kSlow = snap ? 1 : 1 - Math.exp(-dt / 160);
    view.cut += (goal.cut - view.cut) * kSlow;
    view.xrayAmount += (goal.xrayAmount - view.xrayAmount) * kSlow;
    view.xray = view.xray.map((value, i) => value + (goal.xray[i] - value) * kSlow);
    const planStep = snap ? 1 : dt / 1600;
    view.proposed = goal.proposed > view.proposed
      ? Math.min(goal.proposed, view.proposed + planStep)
      : Math.max(goal.proposed, view.proposed - planStep * 1.6);

    const settled = !intro
      && Math.abs(goal.yaw - view.yaw) < 1e-4 && Math.abs(goal.pitch - view.pitch) < 1e-4
      && Math.abs(goal.distance - view.distance) < 1e-3 && Math.abs(goal.cut - view.cut) < 1e-3
      && Math.abs(goal.xrayAmount - view.xrayAmount) < 1e-3 && view.proposed === goal.proposed
      && goal.target.every((value, i) => Math.abs(value - view.target[i]) < 1e-3);
    if (settled) {
      Object.assign(view, {
        yaw: goal.yaw, pitch: goal.pitch, distance: goal.distance, cut: goal.cut,
        target: [...goal.target], xrayAmount: goal.xrayAmount, xray: [...goal.xray],
      });
    }
    // When only the attention glow is moving, 30 frames a second is plenty.
    if (settled && pulsing && time - lastDraw < 32) {
      request();
      return;
    }
    pulse = snap ? 0.6 : 0.5 + 0.5 * Math.sin((time / 1800) * Math.PI * 2);
    lastDraw = time;
    renderer.draw(camera());
    placePins();
    if (stage.classList.contains('is-loading')) stage.classList.remove('is-loading');
    if (!settled || pulsing) request();
    else last = 0;
  }
  function request() {
    if (!frame && alive) frame = requestAnimationFrame(step);
  }

  function setMode(next) {
    mode = next;
    goal.cut = mode === 'section' ? SECTION_CUT : OPEN_CUT;
    for (const button of modeButtons) button.setAttribute('aria-pressed', String(button.dataset.view === mode));
    stage.dataset.view = mode;
    request();
  }
  function setPlan(plan) {
    finishIntro();
    goal.proposed = plan === 'proposed' ? 1 : 0;
    for (const button of planButtons) button.setAttribute('aria-pressed', String(button.dataset.plan === plan));
    stage.dataset.plan = plan;
    request();
  }
  function setXray(index) {
    const area = index === null ? null : areas[index];
    xrayArea = area?.indoorPoint ? index : null;
    goal.xrayAmount = xrayArea === null ? 0 : 1;
    if (xrayArea !== null) {
      goal.xray = [...area.indoorPoint];
      if (view.xrayAmount < 0.02) view.xray = [...area.indoorPoint];
    }
  }
  function zoomBy(factor) {
    finishIntro();
    goal.distance = clamp(goal.distance * factor, 9, 40);
    request();
  }
  function rotateBy(dYaw, dPitch) {
    finishIntro();
    goal.yaw -= dYaw;
    goal.pitch = clamp(goal.pitch + dPitch, 0.08, 1.38);
    request();
  }

  for (const button of modeButtons) button.addEventListener('click', () => setMode(button.dataset.view));
  for (const button of planButtons) button.addEventListener('click', () => setPlan(button.dataset.plan));
  for (const button of zoomButtons) button.addEventListener('click', () => zoomBy(button.dataset.zoom === 'in' ? 0.84 : 1.19));
  function goHome() {
    finishIntro();
    Object.assign(goal, { yaw: HOME.yaw, pitch: HOME.pitch, distance: HOME.distance, target: [...HOME.target] });
    setXray(null);
    setMode('exterior');
  }
  resetButton.addEventListener('click', goHome);

  // Pointer: drag to rotate, two-finger pinch to zoom, click to pick an area.
  const pointers = new Map();
  let pinch = 0;
  let moved = 0;
  canvas.addEventListener('pointerdown', (event) => {
    if (event.pointerType === 'mouse' && event.button !== 0) return;
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    canvas.setPointerCapture(event.pointerId);
    if (pointers.size === 1) moved = 0;
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = Math.hypot(a.x - b.x, a.y - b.y);
    }
    stage.classList.add('is-dragging');
  });
  canvas.addEventListener('pointermove', (event) => {
    const previous = pointers.get(event.pointerId);
    if (!previous) {
      if (event.pointerType === 'mouse') queueHover(event);
      return;
    }
    const current = { x: event.clientX, y: event.clientY };
    pointers.set(event.pointerId, current);
    if (pointers.size === 1) {
      const dx = current.x - previous.x;
      const dy = current.y - previous.y;
      moved += Math.abs(dx) + Math.abs(dy);
      rotateBy(dx * 0.008, dy * 0.006);
    } else if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const distance = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinch) zoomBy(pinch / distance);
      pinch = distance;
      moved = 99;
    }
  });
  function release(event) {
    if (!pointers.has(event.pointerId)) return;
    pointers.delete(event.pointerId);
    if (pointers.size < 2) pinch = 0;
    if (!pointers.size) stage.classList.remove('is-dragging');
  }
  canvas.addEventListener('pointerup', (event) => {
    const wasClick = pointers.size === 1 && moved < 5;
    release(event);
    if (!wasClick) return;
    const rect = canvas.getBoundingClientRect();
    const group = renderer.pick(camera(), event.clientX - rect.left, event.clientY - rect.top);
    const index = groupOf.indexOf(group);
    if (group && index >= 0) onPick(index);
  });
  canvas.addEventListener('pointercancel', release);
  canvas.addEventListener('pointerleave', () => {
    if (hovered && !pointers.size) onHover(null);
    canvas.style.cursor = '';
  });

  let hoverFrame = 0;
  let hoverEvent;
  function queueHover(event) {
    hoverEvent = event;
    if (hoverFrame || intro) return;
    hoverFrame = requestAnimationFrame(() => {
      hoverFrame = 0;
      const rect = canvas.getBoundingClientRect();
      const group = renderer.pick(camera(), hoverEvent.clientX - rect.left, hoverEvent.clientY - rect.top);
      const index = groupOf.indexOf(group);
      canvas.style.cursor = group && index >= 0 ? 'pointer' : '';
      const next = group && index >= 0 ? index : null;
      if ((next === null ? 0 : groupOf[next]) !== hovered) onHover(next);
    });
  }

  // Wheel zooms only with Ctrl/Cmd (trackpad pinch sends ctrlKey); plain scrolling scrolls the page.
  let hintTimer;
  canvas.addEventListener('wheel', (event) => {
    if (!event.ctrlKey && !event.metaKey) {
      hint.textContent = `Hold ${isMac ? '⌘' : 'Ctrl'} and scroll to zoom`;
      stage.classList.add('show-hint');
      clearTimeout(hintTimer);
      hintTimer = setTimeout(() => stage.classList.remove('show-hint'), 1400);
      return;
    }
    event.preventDefault();
    stage.classList.remove('show-hint');
    zoomBy(Math.exp(clamp(event.deltaY, -60, 60) * 0.006));
  }, { passive: false });

  canvas.addEventListener('keydown', (event) => {
    const key = event.key;
    if (key === '+' || key === '=') zoomBy(0.84);
    else if (key === '-' || key === '_') zoomBy(1.19);
    else if (key === 'ArrowLeft') rotateBy(-0.14, 0);
    else if (key === 'ArrowRight') rotateBy(0.14, 0);
    else if (key === 'ArrowUp') rotateBy(0, 0.08);
    else if (key === 'ArrowDown') rotateBy(0, -0.08);
    else return;
    event.preventDefault();
  });

  canvas.addEventListener('webglcontextlost', (event) => {
    event.preventDefault();
    alive = false;
    fail();
  });
  new ResizeObserver(() => request()).observe(canvas);
  new IntersectionObserver(([entry]) => {
    onScreen = entry.isIntersecting;
    if (onScreen) request();
  }).observe(stage);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) request();
  });
  reducedMotion.addEventListener?.('change', () => {
    finishIntro();
    request();
  });
  stage.dataset.view = mode;
  stage.dataset.plan = 'today';
  request();

  return {
    // Select an area, frame it, and fade the walls around it when it is inside the house.
    focus(index) {
      const area = areas[index];
      finishIntro();
      selected = groupOf[index];
      if (area.view === 'exterior' && mode === 'section') setMode('exterior');
      setXray(index);
      if (area.camera) {
        Object.assign(goal, { yaw: area.camera.yaw, pitch: area.camera.pitch, distance: area.camera.distance, target: [...area.camera.target] });
      }
      request();
    },
    // Clear the selection and return to the default view of the whole house.
    overview() {
      selected = 0;
      goHome();
      request();
    },
    setSelected(index) {
      selected = index === null ? 0 : groupOf[index];
      request();
    },
    setHovered(index) {
      hovered = index === null ? 0 : groupOf[index];
      request();
    },
    // Turn the amber glow on for the areas that need attention now (one boolean per area).
    setAttention(list) {
      applyAttention(list);
      request();
    },
  };
}
