import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
let allMonsters = [];
let allBiomes = [];
let allProfessions = [];
let allSpells = [];
let allItems = [];
let statMaxes = {};
let activeTab = "monsters"; // "monsters" | "biomes" | "spells" | "items" | "map"

// Exact percentage coordinates & region hotspot sizes for all 13 biomes on wiki/world-map.jpg
const WORLD_MAP_PINS = [
  { id: "dark_forest", x: 39, y: 15, w: 22, h: 20 },
  { id: "crownwatch", x: 68, y: 17, w: 18, h: 19 },
  { id: "fen", x: 26, y: 31, w: 16, h: 17 },
  { id: "valley", x: 60, y: 34, w: 18, h: 19 },
  { id: "alpine", x: 87, y: 27, w: 18, h: 22 },
  { id: "badlands", x: 18, y: 45, w: 17, h: 20 },
  { id: "mesa", x: 42, y: 49, w: 19, h: 19 },
  { id: "prairie", x: 67, y: 55, w: 16, h: 16 },
  { id: "taiga", x: 84, y: 47, w: 17, h: 18 },
  { id: "dwarven", x: 33, y: 67, w: 16, h: 16 },
  { id: "caldera", x: 25, y: 76, w: 17, h: 17 },
  { id: "coast", x: 56, y: 75, w: 22, h: 20 },
  { id: "hollow", x: 87, y: 71, w: 19, h: 22 },
];
let activeFamily = "all";
let activeSpellRank = "all";
let activeItemCat = "all";
let selectedItemId = null; // "all" | "apprentice" | "adept" | "archmage" | "wizard"
let searchQuery = "";
let sortMode = "default";
let selectedMonsterId = null;
let selectedBiomeId = null;
let selectedProfId = null;
let selectedSpellId = null;
let showShinyVariant = false;
const ROSTER_PAGE_SIZE = 12;
let rosterPage = 0;

// ---------------------------------------------------------------------------
// Three.js 3D Viewer
// ---------------------------------------------------------------------------
const canvas = document.getElementById("viewer-canvas");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.08;

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(40, 1, 0.05, 100);
camera.position.set(2.4, 1.8, 3.2);

const controls = new OrbitControls(camera, canvas);
controls.enableDamping = true;
controls.dampingFactor = 0.07;
controls.autoRotate = true;
controls.autoRotateSpeed = 2.0;
controls.minDistance = 0.8;
controls.maxDistance = 12;

// Warm Mesa studio lighting
const hemiLight = new THREE.HemisphereLight(0xfff4e0, 0x3b2d26, 0.95);
scene.add(hemiLight);

const keyLight = new THREE.DirectionalLight(0xfff1d6, 1.55);
keyLight.position.set(4.5, 7.0, 5.5);
scene.add(keyLight);

const rimLight = new THREE.DirectionalLight(0x7cc8d4, 0.55);
rimLight.position.set(-5.0, 3.5, -4.5);
scene.add(rimLight);

// Subtle pedestal disc
const pedestalGeo = new THREE.CylinderGeometry(0.95, 1.05, 0.08, 36);
const pedestalMat = new THREE.MeshStandardMaterial({
  color: 0x3a2f28,
  roughness: 0.88,
  metalness: 0.08,
});
const pedestal = new THREE.Mesh(pedestalGeo, pedestalMat);
pedestal.position.y = -0.04;
scene.add(pedestal);

const pedestalRingGeo = new THREE.RingGeometry(0.95, 1.0, 36);
const pedestalRingMat = new THREE.MeshBasicMaterial({
  color: 0xe07a3d,
  side: THREE.DoubleSide,
  transparent: true,
  opacity: 0.45,
});
const pedestalRing = new THREE.Mesh(pedestalRingGeo, pedestalRingMat);
pedestalRing.rotation.x = -Math.PI / 2;
pedestalRing.position.y = 0.002;
scene.add(pedestalRing);

const modelAnchor = new THREE.Group();
scene.add(modelAnchor);

let wireframeEnabled = false;
let defaultCamPos = new THREE.Vector3(2.4, 1.8, 3.2);
let defaultTarget = new THREE.Vector3(0, 0.8, 0);

// Shared geometries
const GEO_CACHE = {
  cube: new THREE.BoxGeometry(1, 1, 1),
  quad: new THREE.PlaneGeometry(1, 1),
  sphere: new THREE.SphereGeometry(0.5, 18, 14),
  cylinder: new THREE.CylinderGeometry(0.5, 0.5, 1, 16),
  cone: new THREE.ConeGeometry(0.5, 1, 16),
  torus: new THREE.TorusGeometry(0.64, 0.055, 10, 28),
};

function getGeometry(modelName) {
  return GEO_CACHE[modelName] || GEO_CACHE.cube;
}

const DEG2RAD = Math.PI / 180;

function buildThreeNode(node) {
  const group = new THREE.Group();
  const [px, py, pz] = node.p || [0, 0, 0];
  const [rx, ry, rz] = node.r || [0, 0, 0];
  const [sx, sy, sz] = node.s || [1, 1, 1];

  group.position.set(px, py, pz);
  if (node.fx) {
    group.userData.fx = node.fx;
    group.userData.basePos = [px, py, pz];
    group.userData.phase = node.phase || 0;
  }
  // Ursina applies rotation in Y-X-Z (heading, pitch, roll) order
  group.rotation.order = "YXZ";
  group.rotation.set(rx * DEG2RAD, ry * DEG2RAD, -rz * DEG2RAD);

  if (node.m) {
    const [r, g, b, a = 1] = node.c || [1, 1, 1, 1];
    const col = new THREE.Color(r, g, b);
    const transparent = a < 0.99;

    const mat = node.u
      ? new THREE.MeshBasicMaterial({
          color: col,
          transparent,
          opacity: a,
          wireframe: wireframeEnabled,
          side: node.m === "quad" ? THREE.DoubleSide : THREE.FrontSide,
        })
      : new THREE.MeshStandardMaterial({
          color: col,
          roughness: 0.72,
          metalness: 0.06,
          transparent,
          opacity: a,
          wireframe: wireframeEnabled,
          side: node.m === "quad" ? THREE.DoubleSide : THREE.FrontSide,
        });

    const mesh = new THREE.Mesh(getGeometry(node.m), mat);
    mesh.scale.set(sx, sy, sz);
    group.add(mesh);
  } else {
    group.scale.set(sx, sy, sz);
  }

  if (Array.isArray(node.ch)) {
    for (const child of node.ch) {
      group.add(buildThreeNode(child));
    }
  }
  return group;
}

function clearModelAnchor() {
  while (modelAnchor.children.length > 0) {
    const child = modelAnchor.children[0];
    child.traverse((obj) => {
      if (obj.isMesh && obj.material) {
        obj.material.dispose();
      }
    });
    modelAnchor.remove(child);
  }
}

function load3DModel(modelTree, { isDiorama = false, skyColors = null } = {}) {
  clearModelAnchor();
  if (!modelTree) return;

  const built = buildThreeNode(modelTree);
  modelAnchor.add(built);

  // Auto-ground and auto-frame camera based on actual bounding box
  const box = new THREE.Box3().setFromObject(built);
  const size = new THREE.Vector3();
  const center = new THREE.Vector3();
  box.getSize(size);
  box.getCenter(center);

  // Sit cleanly on top of pedestal (y = 0)
  built.position.y -= box.min.y;
  built.position.x -= center.x;
  built.position.z -= center.z;

  // Hide circular pedestal for floating biome dioramas; show for monsters
  pedestal.visible = !isDiorama;
  pedestalRing.visible = !isDiorama;
  if (!isDiorama) {
    const footprint = Math.max(0.75, Math.hypot(size.x, size.z) * 0.65);
    pedestal.scale.set(footprint, 1, footprint);
    pedestalRing.scale.set(footprint, footprint, 1);
  }

  // Subtle biome sky tint behind diorama
  const viewerShell = canvas.parentElement;
  if (isDiorama && skyColors) {
    const [zr, zg, zb] = skyColors.sky_zenith;
    const [hr, hg, hb] = skyColors.sky_horizon;
    viewerShell.style.background = `radial-gradient(circle at 50% 34%, rgba(${hr},${hg},${hb},0.34) 0%, rgba(${zr},${zg},${zb},0.28) 52%, #14100e 100%)`;
  } else {
    viewerShell.style.background = "";
  }

  const radius = Math.max(size.x, size.y, size.z, 0.8) * 0.5;
  const dist = isDiorama ? Math.max(3.6, radius * 3.1) : Math.max(2.1, radius * 3.4);
  const targetY = size.y * (isDiorama ? 0.42 : 0.52);

  defaultTarget.set(0, targetY, 0);
  defaultCamPos.set(
    dist * (isDiorama ? 0.72 : 0.58),
    targetY + dist * (isDiorama ? 0.56 : 0.36),
    dist * (isDiorama ? 0.78 : 0.85)
  );

  camera.position.copy(defaultCamPos);
  controls.target.copy(defaultTarget);
  controls.update();
}

function resizeRenderer() {
  const rect = canvas.parentElement.getBoundingClientRect();
  const w = Math.max(1, Math.floor(rect.width));
  const h = Math.max(1, Math.floor(rect.height));
  renderer.setSize(w, h, false);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
}

window.addEventListener("resize", resizeRenderer);
resizeRenderer();

function animate() {
  requestAnimationFrame(animate);
  const t = performance.now() * 0.001;
  modelAnchor.traverse((obj) => {
    const fx = obj.userData?.fx;
    if (!fx) return;
    if (fx === "projectile") {
      const [bx, by, bz] = obj.userData.basePos || [0, 1, 0.8];
      const cycle = (t * 0.85) % 1.0;
      obj.position.set(bx, by + Math.sin(t * 6.0) * 0.05, bz + cycle * 1.45);
      const pulse = 0.85 + 0.25 * Math.sin(t * 14.0);
      obj.scale.setScalar(pulse * (1.0 - Math.max(0, cycle - 0.8) * 3.5));
      obj.rotation.z = t * 4.2;
    } else if (fx === "aura") {
      obj.rotation.y = t * 1.65;
      obj.position.y = Math.sin(t * 3.2) * 0.14;
      const pulse = 0.94 + 0.10 * Math.sin(t * 6.5);
      obj.scale.set(pulse, 1.0 + 0.12 * Math.sin(t * 5.0), pulse);
    } else if (fx === "overhead_cross") {
      const [bx, by, bz] = obj.userData.basePos || [0, 2.28, 0];
      obj.position.set(bx, by + Math.sin(t * 3.4) * 0.08, bz);
      obj.rotation.y = t * 1.25;
      const pulse = 0.96 + 0.08 * Math.sin(t * 6.0);
      obj.scale.setScalar(pulse);
    } else if (fx === "overhead_clock") {
      // Frozen analog clock suspended over target's head — completely motionless in space & time!
      const [bx, by, bz] = obj.userData.basePos || [0, 2.34, 0];
      obj.position.set(bx, by, bz);
    } else if (fx === "sky_bolt") {
      // Single yellow downward strike plunging from above onto the target
      const p = (t * 0.62) % 1.0;
      const descending = p < 0.42;
      obj.visible = descending;
      if (descending) {
        const q = p / 0.42;
        obj.position.set(0, 4.4 - q * 3.55, 0);
        obj.rotation.y = t * 5.2;
        const fade = q < 0.12 ? q / 0.12 : (q > 0.85 ? Math.max(0.0, (1.0 - q) / 0.15) : 1.0);
        obj.traverse((ch) => {
          if (ch.isMesh && ch.material) {
            ch.material.transparent = true;
            ch.material.opacity = 0.95 * fade;
          }
        });
      }
    } else if (fx === "holy_spear") {
      // Holy Bolt: a fast, perfectly straight spear of light flying tip-first (-Z) into the undead target
      const [bx, by, bz] = obj.userData.basePos || [0, 1.15, 3.2];
      const p = (t * 0.8) % 1.0;
      const flying = p < 0.42;
      obj.visible = flying;
      if (flying) {
        const q = p / 0.42;
        obj.position.set(bx, by, bz - q * (bz - 0.62));
      }
    } else if (fx === "holy_flash") {
      // Brief white burst where the spear lands
      const p = (t * 0.8) % 1.0;
      const lit = p >= 0.40 && p <= 0.70;
      obj.visible = lit;
      if (lit) {
        const q = (p - 0.40) / 0.30;
        const intensity = q < 0.2 ? q / 0.2 : Math.max(0.0, 1.0 - (q - 0.2) / 0.8);
        obj.scale.setScalar(0.7 + 0.8 * q);
        obj.traverse((ch) => {
          if (ch.isMesh && ch.material) {
            ch.material.transparent = true;
            ch.material.opacity = 0.85 * intensity;
          }
        });
      }
    } else if (fx === "smite_cross") {
      // Smite: large white cross blazes in over the target's head, then fades as the body glow takes over
      const [bx, by, bz] = obj.userData.basePos || [0, 2.75, 0];
      const p = (t * 0.5) % 1.0;
      const fadeIn = Math.min(1.0, p / 0.18);
      const fadeOut = p < 0.42 ? 1.0 : Math.max(0.0, 1.0 - (p - 0.42) / 0.30);
      obj.visible = p < 0.72;
      obj.position.set(bx, by + Math.sin(t * 6.0) * 0.05, bz);
      obj.rotation.y = t * 1.2;
      obj.scale.setScalar(0.75 + 0.25 * fadeIn);
      obj.traverse((ch) => {
        if (ch.isMesh && ch.material) {
          ch.material.transparent = true;
          ch.material.opacity = 0.96 * fadeIn * fadeOut;
        }
      });
    } else if (fx === "smite_glow") {
      // Smite: white light envelops the whole body right after the cross appears
      const p = (t * 0.5) % 1.0;
      const lit = p >= 0.30 && p <= 0.92;
      obj.visible = lit;
      if (lit) {
        const q = (p - 0.30) / 0.62;
        const intensity = q < 0.3 ? q / 0.3 : Math.max(0.0, 1.0 - (q - 0.3) / 0.7);
        const sc = 0.94 + 0.26 * intensity;
        obj.scale.set(sc, 1.0, sc);
        obj.traverse((ch) => {
          if (ch.isMesh && ch.material) {
            ch.material.transparent = true;
            ch.material.opacity = 0.7 * intensity;
          }
        });
      }
    } else if (fx === "sky_bolt_flash") {
      // Brief bright-yellow illumination enveloping the target right as Adept's Bolt strikes
      const p = (t * 0.62) % 1.0;
      const lit = p >= 0.36 && p <= 0.76;
      obj.visible = lit;
      if (lit) {
        const q = (p - 0.36) / 0.40;
        const intensity = q < 0.18 ? q / 0.18 : Math.max(0.0, 1.0 - (q - 0.18) / 0.82);
        const sc = 0.96 + 0.24 * q;
        obj.scale.set(sc, 1.0, sc);
        obj.traverse((ch) => {
          if (ch.isMesh && ch.material) {
            ch.material.transparent = true;
            ch.material.opacity = 0.64 * intensity;
          }
        });
      }
    } else if (fx === "falling_arrows") {
      // 4 crisp downward-pointed orange arrows languidly descending from top to bottom and phasing out
      const p = (t * 0.22) % 1.0;
      obj.position.y = 1.92 - p * 1.72;
      let fade = 1.0;
      if (p < 0.16) fade = p / 0.16;
      else if (p > 0.64) fade = Math.max(0.0, (1.0 - p) / 0.36);
      obj.traverse((ch) => {
        if (ch.isMesh && ch.material) {
          ch.material.transparent = true;
          ch.material.opacity = 0.96 * fade;
        }
      });
    } else if (fx === "rising_arrows") {
      // 4 crisp upward-pointed cyan arrows rising briskly from bottom to top (~2.6x faster than Slow)
      const p = (t * 0.58) % 1.0;
      obj.position.y = 0.22 + p * 1.48;
      obj.rotation.y = t * 0.72;
      let fade = 1.0;
      if (p < 0.14) fade = p / 0.14;
      else if (p > 0.68) fade = Math.max(0.0, (1.0 - p) / 0.32);
      obj.traverse((ch) => {
        if (ch.isMesh && ch.material) {
          ch.material.transparent = true;
          ch.material.opacity = 0.96 * fade;
        }
      });
    } else if (fx === "status_poison" || fx === "status_frailty" || fx === "status_silence" || fx === "status_sleep" || fx === "status_dread" || fx === "status_charm" || fx === "venom_mist" || fx === "dispel_burst") {
      // Affliction spells: each FX root animates its blocky children (see wiki/export.py `_wiki_status_fx`)
      const kids = obj.children;
      const n = Math.max(1, kids.length);
      const fadeTo = (node, a) => node.traverse((ch) => {
        if (ch.isMesh && ch.material) { ch.material.transparent = true; ch.material.opacity = Math.max(0, Math.min(1, a)); }
      });
      if (fx === "status_poison") {
        // Toxic bubbles spiral upward, shrinking and fading
        kids.forEach((k, i) => {
          const p = (t * 0.46 + i / n) % 1.0;
          const ang = i * 0.95 + t * 1.7;
          const r = 0.46 + 0.10 * Math.sin(t * 2.2 + i);
          k.position.set(Math.cos(ang) * r, 0.12 + p * 1.7, Math.sin(ang) * r);
          k.scale.setScalar(0.55 + 0.7 * (1.0 - p));
          k.rotation.set(t + i * 0.3, t * 1.5, 0);
          fadeTo(k, Math.min(1, p * 5) * Math.min(1, (1 - p) * 3.5));
        });
      } else if (fx === "venom_mist") {
        // child 0 = floor, 1..14 = billowing puffs, 15.. = rising bubbles
        kids.forEach((k, i) => {
          if (i === 0) { fadeTo(k, 0.40 + 0.08 * Math.sin(t * 1.5)); return; }
          if (i <= 14) {
            const a = (i - 1) * (Math.PI * 2 / 14) + t * ((i % 2) ? 0.32 : -0.26);
            const d = (0.35 + 1.15 * ((((i - 1) * 37) % 10) / 10)) * (0.9 + 0.12 * Math.sin(t * 1.4 + i));
            k.position.set(Math.cos(a) * d, 0.26 + 0.2 * (0.5 + 0.5 * Math.sin(t * 1.7 + i * 0.8)), Math.sin(a) * d);
            k.rotation.y = a + t * 0.25;
            k.scale.setScalar(1.0 + 0.12 * Math.sin(t * 2.1 + i * 1.3));
            fadeTo(k, 0.40);
          } else {
            const j = i - 15;
            const p = (t * 0.40 + j / 9) % 1.0;
            const a = (j / 9) * Math.PI * 6 + t * 0.9;
            const rad = 0.3 + 1.0 * (((j * 53) % 10) / 10);
            k.position.set(Math.cos(a) * rad, 0.15 + p * 1.5, Math.sin(a) * rad);
            k.scale.setScalar(1.0 - 0.5 * p);
            k.rotation.set(t * 1.4, t * 1.9, 0);
            fadeTo(k, Math.min(1, (1 - p) * 3));
          }
        });
      } else if (fx === "status_frailty") {
        // 6 shards orbit and flicker; the last two children are the cracked weak-point X underfoot
        kids.forEach((k, i) => {
          if (i < 6) {
            const a = i * (Math.PI * 2 / 6) - t * 1.1;
            k.position.set(Math.cos(a) * 0.78, 0.72 + 0.34 * Math.sin(t * 1.9 + i * 1.3), Math.sin(a) * 0.78);
            k.rotation.set(0, -a, (28 + 40 * Math.sin(t * 2.4 + i)) * Math.PI / 180);
            fadeTo(k, 0.55 + 0.45 * Math.abs(Math.sin(t * 5 + i * 1.7)));
          } else {
            k.rotation.y = (i === 6 ? 0.785 : -0.785) + t * 0.38;
            fadeTo(k, 0.5 + 0.25 * Math.sin(t * 3));
          }
        });
      } else if (fx === "status_silence") {
        // Sealed rune ring with a slash through it, bobbing above the target's head
        const [bx, by, bz] = obj.userData.basePos || [0, 2.34, 0];
        obj.position.set(bx, by + 0.05 * Math.sin(t * 2.6), bz);
        fadeTo(obj, 0.9 + 0.1 * Math.sin(t * 5));
      } else if (fx === "status_sleep") {
        // Three Zs drifting up and to the right, growing and fading
        kids.forEach((k, i) => {
          const p = (t * 0.34 + i / n) % 1.0;
          k.position.set(0.18 + 0.5 * p + 0.05 * Math.sin(t * 3 + i), 2.1 + 0.95 * p, 0);
          k.scale.setScalar(0.45 + 0.95 * p);
          fadeTo(k, Math.min(1, p * 6) * Math.min(1, (1 - p) * 3));
        });
      } else if (fx === "status_dread") {
        // Wide, shaking eyes overhead and falling sweat drops
        kids.forEach((k, i) => {
          if (i === 0) { k.position.x = Math.sin(t * 41) * 0.022; return; }
          const p = (t * 0.7 + i / n) % 1.0;
          const side = (i % 2) ? 1 : -1;
          k.position.set(side * (0.34 + 0.05 * i), 2.22 - 0.62 * p, 0);
          fadeTo(k, Math.min(1, p * 8) * Math.min(1, (1 - p) * 3));
        });
      } else if (fx === "status_charm") {
        // Hearts float up in a lazy sway
        kids.forEach((k, i) => {
          const p = (t * 0.30 + i / n) % 1.0;
          k.position.set(Math.sin(t * 2.3 + i * 2.1) * 0.42, 1.4 + 1.05 * p, Math.cos(t * 2.3 + i * 2.1) * 0.2);
          k.scale.setScalar(0.8 + 0.25 * Math.sin(t * 7 + i));
          fadeTo(k, Math.min(1, p * 6) * Math.min(1, (1 - p) * 3));
        });
      } else if (fx === "dispel_burst") {
        // 3 expanding pale-gold rings + 10 sparks thrown outward, repeating
        const cyc = (t * 0.55) % 1.0;
        kids.forEach((k, i) => {
          if (i < 3) {
            const q = Math.max(0, Math.min(1, cyc * 1.25 - i * 0.14));
            k.scale.set(0.5 + 2.6 * q, 0.04, 0.5 + 2.6 * q);
            k.rotation.y = t * 0.9 + i;
            fadeTo(k, 0.8 * (1 - q) * (q > 0 ? 1 : 0));
          } else {
            const j = i - 3;
            const a = j * (Math.PI * 2 / 7) + 0.4;
            const rr = 0.2 + 1.6 * cyc;
            k.position.set(Math.cos(a) * rr, 0.1 + 0.7 * Math.sin(cyc * Math.PI) * ((j % 3) + 1) / 2, Math.sin(a) * rr);
            k.rotation.set(t * 3, t * 4, 0);
            k.scale.setScalar(1.0 - 0.7 * cyc);
            fadeTo(k, 1 - cyc);
          }
        });
      }
    } else if (fx === "cosmic_nova") {
      // Expanding radial starlight shockwave rings + 6 crackling plasma-lightning spokes (like Chain Lightning)
      const p = (t * 0.62) % 1.0;
      const rad = 0.52 + p * 2.15;
      const fade = Math.max(0.0, 1.0 - p);
      // Children 0 & 1 are the two expanding shockwave torus rings
      if (obj.children[0]) {
        obj.children[0].scale.set(rad, rad, 1.0);
        obj.children[0].rotation.z = t * 1.1;
        if (obj.children[0].material) {
          obj.children[0].material.transparent = true;
          obj.children[0].material.opacity = 0.88 * fade;
        }
      }
      if (obj.children[1]) {
        obj.children[1].scale.set(rad * 0.76, rad * 0.76, 1.0);
        obj.children[1].rotation.z = -t * 1.4;
        if (obj.children[1].material) {
          obj.children[1].material.transparent = true;
          obj.children[1].material.opacity = 0.92 * fade;
        }
      }
      const nSpokes = 6;
      const nSeg = 4;
      const pulse = 0.86 + 0.28 * Math.sin(t * 56.0);
      const amp = 0.12 + rad * 0.055;
      let cursor = 2;
      for (let sIdx = 0; sIdx < nSpokes; sIdx++) {
        const baseAng = (sIdx * Math.PI * 2.0) / nSpokes + t * 0.65;
        const fxv = Math.cos(baseAng);
        const fzv = Math.sin(baseAng);
        const rxv = -fzv;
        const rzv = fxv;
        const pts = [];
        for (let i = 0; i <= nSeg; i++) {
          const frac = i / nSeg;
          const rCur = 0.24 + (rad - 0.24) * frac;
          let bx = fxv * rCur;
          let by = 0.26 + 0.12 * Math.sin(frac * Math.PI);
          let bz = fzv * rCur;
          if (i > 0 && i < nSeg) {
            const env = Math.sin(frac * Math.PI);
            const lat =
              env * amp * (0.68 * Math.sin(t * 46.0 + sIdx * 1.9 + i * 2.3) + 0.32 * Math.cos(t * 74.0 - sIdx * 2.7 - i * 3.1));
            const vrt =
              env * amp * (0.62 * Math.cos(t * 40.0 + sIdx * 2.2 + i * 2.7) + 0.38 * Math.sin(t * 62.0 + i * 1.8));
            bx += rxv * lat;
            by += vrt;
            bz += rzv * lat;
          }
          pts.push([bx, by, bz]);
        }
        for (let i = 0; i < nSeg; i++) {
          const p0 = pts[i];
          const p1 = pts[i + 1];
          const mx = (p0[0] + p1[0]) * 0.5;
          const my = (p0[1] + p1[1]) * 0.5;
          const mz = (p0[2] + p1[2]) * 0.5;
          const dx = p1[0] - p0[0];
          const dy = p1[1] - p0[1];
          const dz = p1[2] - p0[2];
          const len = Math.max(0.05, Math.sqrt(dx * dx + dy * dy + dz * dz));
          const yaw = Math.atan2(dx, dz);
          const pitch = -Math.atan2(dy, Math.max(1e-4, Math.hypot(dx, dz)));
          const outer = obj.children[cursor++];
          const core = obj.children[cursor++];
          if (outer) {
            outer.position.set(mx, my, mz);
            outer.rotation.set(pitch, yaw, 0);
            outer.scale.set(0.088 * pulse, 0.088 * pulse, len * 1.18);
            if (outer.material) {
              outer.material.transparent = true;
              outer.material.opacity = 0.92 * fade;
            }
          }
          if (core) {
            core.position.set(mx, my, mz);
            core.rotation.set(pitch, yaw, 0);
            core.scale.set(0.04 * pulse, 0.04 * pulse, len * 1.14);
            if (core.material) {
              core.material.transparent = true;
              core.material.opacity = 0.98 * fade;
            }
          }
        }
        const tipSpark = obj.children[cursor++];
        if (tipSpark) {
          const tip = pts[nSeg];
          const sp = (0.16 + 0.07 * Math.sin(t * 50.0 + sIdx)) * (0.45 + 0.55 * fade);
          tipSpark.position.set(tip[0], tip[1], tip[2]);
          tipSpark.scale.set(sp, sp, sp);
          tipSpark.rotation.set(t * 4.5, t * 5.2, sIdx * 0.6);
          if (tipSpark.material) {
            tipSpark.material.transparent = true;
            tipSpark.material.opacity = 0.95 * fade;
          }
        }
      }
    } else if (fx === "void_maw") {
      // Nebulous black-hole expanse swirling and pulsing on the floor
      obj.rotation.y = t * 0.35;
      const pulse = 0.96 + 0.06 * Math.sin(t * 2.6);
      obj.scale.set(pulse, 1.0, pulse);
      obj.children.forEach((ch, idx) => {
        if (idx < 4) {
          ch.rotation.y = (idx % 2 === 0 ? 1 : -1) * t * (0.28 + idx * 0.06);
        } else if (idx >= 12) {
          // Inward-spiraling accretion motes
          const phase = (idx - 12) / 6.0;
          const p = (t * 0.42 + phase) % 1.0;
          const ang = phase * Math.PI * 2.0 + t * 1.3 + p * 2.4;
          const rad = 1.12 * (1.0 - 0.88 * p);
          ch.position.set(Math.cos(ang) * rad, 0.24 * (1.0 - p) + 0.03, Math.sin(ang) * rad);
          const ms = 0.12 * (1.0 - 0.45 * p);
          ch.scale.set(ms, ms, ms);
          ch.rotation.x = t * 1.8;
          ch.rotation.z = t * 1.4;
        }
      });
    } else if (fx === "chain_lightning") {
      // High-frequency vibrating yellow chain of lightning crackling forward from the Overseer
      const nSeg = 10;
      const totalLen = 2.85;
      const segLen = totalLen / nSeg;
      const pts = [];
      for (let i = 0; i <= nSeg; i++) {
        const frac = i / nSeg;
        const env = Math.sin(frac * Math.PI);
        const lx =
          i === 0 || i === nSeg
            ? 0
            : env * (0.20 * Math.sin(t * 42.0 + i * 2.1) + 0.09 * Math.cos(t * 68.0 - i * 3.3));
        const ly =
          i === 0 || i === nSeg
            ? 0
            : env * (0.16 * Math.cos(t * 36.0 + i * 2.6) + 0.08 * Math.sin(t * 58.0 + i * 1.9));
        pts.push([lx, ly, frac * totalLen]);
      }
      const pulse = 0.88 + 0.28 * Math.sin(t * 52.0);
      // Origin spark (index 0)
      if (obj.children[0]) {
        const sp = 0.24 + 0.09 * Math.sin(t * 46.0);
        obj.children[0].scale.set(sp, sp, sp);
        obj.children[0].rotation.set(t * 4.2, t * 5.1, 0.6);
      }
      for (let i = 0; i < nSeg; i++) {
        const p0 = pts[i];
        const p1 = pts[i + 1];
        const mx = (p0[0] + p1[0]) * 0.5;
        const my = (p0[1] + p1[1]) * 0.5;
        const mz = (p0[2] + p1[2]) * 0.5;
        const dx = p1[0] - p0[0];
        const dy = p1[1] - p0[1];
        const dz = p1[2] - p0[2];
        const len = Math.max(0.05, Math.sqrt(dx * dx + dy * dy + dz * dz));
        const yaw = Math.atan2(dx, dz);
        const pitch = -Math.atan2(dy, Math.max(1e-4, Math.hypot(dx, dz)));
        const outer = obj.children[1 + i * 2];
        const core = obj.children[1 + i * 2 + 1];
        if (outer) {
          outer.position.set(mx, my, mz);
          outer.rotation.set(pitch, yaw, 0);
          outer.scale.set(0.10 * pulse, 0.10 * pulse, len * 1.18);
        }
        if (core) {
          core.position.set(mx, my, mz);
          core.rotation.set(pitch, yaw, 0);
          core.scale.set(0.045 * pulse, 0.045 * pulse, len * 1.15);
        }
      }
      const endSpark = obj.children[1 + nSeg * 2];
      if (endSpark) {
        const sp2 = 0.28 + 0.11 * Math.cos(t * 50.0);
        endSpark.scale.set(sp2, sp2, sp2);
        endSpark.rotation.set(-t * 4.6, t * 4.9, 0.4);
      }
    } else if (fx === "rising_ring") {
      const phase = obj.userData?.phase || 0;
      const p = (t * 0.56 + phase) % 1.0;
      obj.position.y = 0.08 + p * 1.78;
      const sc = 0.88 + 0.32 * p;
      obj.scale.set(sc, 1.0 - 0.35 * p, sc);
      obj.rotation.y = t * 0.85 + phase * Math.PI;
      let fade = 1.0;
      if (p < 0.14) fade = p / 0.14;
      else if (p > 0.66) fade = Math.max(0.0, (1.0 - p) / 0.34);
      obj.traverse((ch) => {
        if (ch.isMesh && ch.material) {
          ch.material.transparent = true;
          ch.material.opacity = 0.90 * fade;
        }
      });
    } else if (fx === "unwind_coil") {
      // Blue magical coil starting from the base of the player and slowly spiraling & tapering upward
      const nSteps = Math.max(1, Math.floor(obj.children.length / 2));
      const turns = Math.PI * 6.0;
      const spin = t * 1.15;
      const rise = (t * 0.22) % 1.0;
      for (let i = 0; i < nSteps; i++) {
        const s0 = ((i / nSteps) + rise) % 1.0;
        const s1 = Math.min(1.02, s0 + 1.0 / nSteps);
        const r0 = 0.86 * (1.0 - 0.81 * s0);
        const r1 = 0.86 * (1.0 - 0.81 * Math.min(1.0, s1));
        const y0 = 0.08 + s0 * 1.88;
        const y1 = 0.08 + s1 * 1.88;
        const a0 = s0 * turns - spin;
        const a1 = s1 * turns - spin;
        const x0 = Math.cos(a0) * r0;
        const z0 = Math.sin(a0) * r0;
        const x1 = Math.cos(a1) * r1;
        const z1 = Math.sin(a1) * r1;
        const mx = (x0 + x1) * 0.5;
        const my = (y0 + y1) * 0.5;
        const mz = (z0 + z1) * 0.5;
        const dx = x1 - x0;
        const dy = y1 - y0;
        const dz = z1 - z0;
        const segLen = Math.max(0.05, Math.sqrt(dx * dx + dy * dy + dz * dz));
        const yaw = Math.atan2(dx, dz);
        const pitch = -Math.atan2(dy, Math.max(1e-4, Math.hypot(dx, dz)));
        const th = 0.078 * (1.0 - 0.44 * s0);
        let fade = 1.0;
        if (s0 < 0.10) fade = s0 / 0.10;
        else if (s0 > 0.86) fade = Math.max(0.0, (1.0 - s0) / 0.14);
        const outer = obj.children[i * 2];
        const core = obj.children[i * 2 + 1];
        if (outer) {
          outer.position.set(mx, my, mz);
          outer.rotation.set(pitch, yaw, 0);
          outer.scale.set(th, th * 0.78, segLen * 1.18);
          if (outer.material) {
            outer.material.transparent = true;
            outer.material.opacity = 0.90 * fade;
          }
        }
        if (core) {
          core.position.set(mx, my, mz);
          core.rotation.set(pitch, yaw, 0);
          core.scale.set(th * 0.44, th * 0.38, segLen * 1.14);
          if (core.material) {
            core.material.transparent = true;
            core.material.opacity = 0.98 * fade;
          }
        }
      }
    }
  });
  controls.update();
  renderer.render(scene, camera);
}
animate();

// Viewer toolbar buttons
const btnAutoRotate = document.getElementById("btn-autorotate");
const btnWireframe = document.getElementById("btn-wireframe");
const btnResetCam = document.getElementById("btn-reset-cam");
const btnShiny = document.getElementById("btn-shiny");

btnShiny.addEventListener("click", () => {
  if (activeTab !== "items" || !selectedItemId) return;
  const it = allItems.find((x) => x.id === selectedItemId);
  if (!it || !it._prof) return;
  showShinyVariant = !showShinyVariant;
  selectItem(selectedItemId, { keepShiny: true });
});

btnAutoRotate.addEventListener("click", () => {
  controls.autoRotate = !controls.autoRotate;
  btnAutoRotate.classList.toggle("active", controls.autoRotate);
});

btnWireframe.addEventListener("click", () => {
  wireframeEnabled = !wireframeEnabled;
  btnWireframe.classList.toggle("active", wireframeEnabled);
  modelAnchor.traverse((obj) => {
    if (obj.isMesh && obj.material) {
      obj.material.wireframe = wireframeEnabled;
    }
  });
});

btnResetCam.addEventListener("click", () => {
  camera.position.copy(defaultCamPos);
  controls.target.copy(defaultTarget);
  controls.update();
});

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
function familyClass(family) {
  const known = new Set(["undead", "beast", "humanoid", "aquatic", "fiend", "ooze", "critter"]);
  return known.has(family) ? `fam-${family}` : "fam-generic";
}

function formatBiome(id) {
  return id
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

const BIOME_COMPASS_FULL = {
  mesa: "Central",
  valley: "North",
  alpine: "North East",
  taiga: "East",
  prairie: "East",
  dwarven: "South West",
  fen: "North West",
  badlands: "West",
  coast: "South",
  hollow: "South East",
  caldera: "South West",
  dark_forest: "North West",
  crownwatch: "North East",
};

function formatCompassFull(biome) {
  if (!biome) return "";
  if (BIOME_COMPASS_FULL[biome.id]) return BIOME_COMPASS_FULL[biome.id];
  const r = (biome.region || "").toLowerCase();
  if (r.includes("northwest")) return "North West";
  if (r.includes("northeast")) return "North East";
  if (r.includes("southwest")) return "South West";
  if (r.includes("southeast")) return "South East";
  if (r.includes("north")) return "North";
  if (r.includes("south")) return "South";
  if (r.includes("west")) return "West";
  if (r.includes("east")) return "East";
  return "Central";
}

function formatDamage(stats) {
  if (stats.damage_min === stats.damage_max) return `${stats.damage_max}`;
  return `${stats.damage_min}–${stats.damage_max}`;
}

function renderSwatches(palette) {
  return (palette || [])
    .map((entry) => {
      if (Array.isArray(entry)) {
        const [r, g, b] = entry;
        return `<span class="swatch" style="background:rgb(${r},${g},${b})"></span>`;
      }
      if (typeof entry === "string") {
        return `<span class="swatch" style="background:${entry}"></span>`;
      }
      const [r, g, b] = entry.rgb || [200, 200, 200];
      const name = entry.name || "";
      const tipAttr = name
        ? ` data-tooltip="${name}" title="${name}" aria-label="${name}"`
        : "";
      return `<span class="swatch" style="background:rgb(${r},${g},${b})"${tipAttr}></span>`;
    })
    .join("");
}

function extractPalette(modelNode, maxColors = 4) {
  const counts = new Map();
  function walk(n) {
    if (!n) return;
    if (n.m && Array.isArray(n.c)) {
      const [r, g, b] = n.c;
      const key = `${Math.round(r * 255)},${Math.round(g * 255)},${Math.round(b * 255)}`;
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    if (Array.isArray(n.ch)) n.ch.forEach(walk);
  }
  walk(modelNode);
  return [...counts.entries()]
    .sort((a, b) => b[1] - a[1])
    .slice(0, maxColors)
    .map(([rgb]) => `rgb(${rgb})`);
}

function computeStatMaxes(monsters) {
  const maxOf = (fn, fallback = 1) => Math.max(fallback, ...monsters.map(fn));
  return {
    max_hp: maxOf((m) => m.stats.max_hp, 10),
    damage_max: maxOf((m) => m.stats.damage_max, 3),
    move_speed: maxOf((m) => m.stats.move_speed, 3),
    sight_range: maxOf((m) => m.stats.sight_range, 12),
    attack_range: maxOf((m) => m.stats.attack_range, 10),
    attack_cooldown: maxOf((m) => m.stats.attack_cooldown, 2),
  };
}

// ---------------------------------------------------------------------------
// UI Rendering
// ---------------------------------------------------------------------------
// Secondary (progressive) item filters shown once a core item category is chosen.
const ITEM_FACETS = {
  armor: [
    { key: "type", label: "Type", options: [["caster", "Caster"], ["fighter", "Fighter"], ["leather", "Leather"], ["shield", "Shield"]] },
    { key: "slot", label: "Slot", options: [["head", "Head"], ["chest", "Chest"], ["legs", "Legs"], ["hands", "Hands"], ["feet", "Feet"], ["offhand", "Off-Hand"]] },
    { key: "rarity", label: "Rarity" },
  ],
  weapon: [
    { key: "hands", label: "Handedness", options: [["one_handed", "One-Handed"], ["two_handed", "Two-Handed"]] },
    { key: "ranged", label: "Range", options: [["melee", "Melee"], ["ranged", "Ranged"]] },
    { key: "type", label: "Type" }, // options derived from data (mace, sword, bow...)
    { key: "rarity", label: "Rarity" },
  ],
  trinket: [
    { key: "slot", label: "Slot", options: [["necklace", "Necklace"], ["pocket", "Pocket"]] },
    { key: "rarity", label: "Rarity" },
  ],
  profession: [
    {
      key: "profession",
      label: "Profession",
      options: [
        ["fishing", "Fishing"],
        ["mining", "Mining"],
        ["herbalism", "Herbalism"],
        ["cooking", "Cooking"],
        ["alchemy", "Alchemy"],
        ["forging", "Forging"],
      ],
    },
  ],
};

const PROF_LABELS = {
  fishing: "Fishing",
  mining: "Mining",
  herbalism: "Herbalism",
  cooking: "Cooking",
  alchemy: "Alchemy",
  forging: "Forging",
};

const PROF_RARITY_META = {
  common: { tier: 1, label: "Common", rgb: [243, 234, 220] },
  uncommon: { tier: 2, label: "Uncommon", rgb: [126, 226, 160] },
  rare: { tier: 3, label: "Rare", rgb: [124, 196, 255] },
  mythic: { tier: 4, label: "Mythic", rgb: [245, 196, 94] },
};

function professionToItem(p) {
  const profLabel = PROF_LABELS[p.profession] || formatBiome(p.profession || "profession");
  const rMeta = PROF_RARITY_META[p.rarity] || {
    tier: 1,
    label: (p.rarity || "common").charAt(0).toUpperCase() + (p.rarity || "common").slice(1),
    rgb: [226, 232, 240],
  };
  return {
    id: p.id,
    name: p.name,
    category: "profession",
    category_label: "Profession",
    subtype: p.profession,
    subtype_label: profLabel,
    taxonomy_path: `Item > Profession > ${profLabel}`,
    rarity: p.rarity,
    rarity_label: rMeta.label,
    rarity_tier: rMeta.tier,
    rarity_rgb: rMeta.rgb,
    description: p.description || "No field notes recorded yet.",
    model: p.model,
    palette: p.palette,
    part_count: p.part_count,
    filters: { profession: p.profession },
    stats: {},
    _prof: p,
  };
}
let activeItemFacets = {};

function itemFacetValue(it, key) {
  return key === "rarity" ? it.rarity : (it.filters || {})[key];
}

function itemFacetOptions(facet, catItems) {
  if (facet.options) return facet.options;
  if (facet.key === "rarity") {
    const seen = new Map();
    for (const it of catItems) if (!seen.has(it.rarity)) seen.set(it.rarity, [it.rarity_tier, it.rarity_label]);
    return [...seen.entries()].sort((a, b) => a[1][0] - b[1][0]).map(([id, v]) => [id, v[1]]);
  }
  const vals = [...new Set(catItems.map((it) => itemFacetValue(it, facet.key)).filter(Boolean))].sort();
  return vals.map((v) => [v, v.charAt(0).toUpperCase() + v.slice(1)]);
}

function renderItemSubFilters(container) {
  let sub = document.getElementById("item-subfilters");
  if (!sub) {
    sub = document.createElement("div");
    sub.id = "item-subfilters";
    sub.className = "item-subfilters";
    container.insertAdjacentElement("afterend", sub);
  }
  sub.innerHTML = "";
  const facets = activeTab === "items" ? ITEM_FACETS[activeItemCat] : null;
  sub.classList.toggle("hidden", !facets);
  if (!facets) return;

  const catItems = allItems.filter((it) => it.category === activeItemCat);
  for (const facet of facets) {
    // Count options against the other active facets so the choices stay progressive.
    const others = catItems.filter((it) =>
      Object.entries(activeItemFacets).every(([k, v]) => k === facet.key || itemFacetValue(it, k) === v)
    );
    const row = document.createElement("div");
    row.className = "subfilter-row";
    const lbl = document.createElement("span");
    lbl.className = "subfilter-label";
    lbl.textContent = facet.label;
    row.appendChild(lbl);
    const pills = document.createElement("div");
    pills.className = "filter-pills";
    const options = [["all", "All"], ...itemFacetOptions(facet, catItems)];
    for (const [val, text] of options) {
      const count = val === "all" ? others.length : others.filter((it) => itemFacetValue(it, facet.key) === val).length;
      if (val !== "all" && count === 0 && activeItemFacets[facet.key] !== val && !facet.options) continue;
      const el = document.createElement("button");
      el.type = "button";
      const isActive = (activeItemFacets[facet.key] || "all") === val;
      el.className = `filter-pill${isActive ? " active" : ""}`;
      el.textContent = `${text} (${count})`;
      el.addEventListener("click", () => {
        if (val === "all") delete activeItemFacets[facet.key];
        else activeItemFacets[facet.key] = val;
        rosterPage = 0;
        renderFamilyFilters();
        renderRoster();
      });
      pills.appendChild(el);
    }
    row.appendChild(pills);
    sub.appendChild(row);
  }
}

function renderFamilyFilters() {
  const container = document.getElementById("family-filters");
  container.innerHTML = "";
  renderItemSubFilters(container);

  if (activeTab === "items") {
    const catOrder = [
      ["armor", "Armor"],
      ["weapon", "Weapons"],
      ["trinket", "Trinkets"],
      ["consumable", "Consumables"],
      ["profession", "Professions"],
    ];
    const counts = new Map();
    for (const it of allItems) {
      counts.set(it.category, (counts.get(it.category) || 0) + 1);
    }
    const buttons = [
      { id: "all", label: `All (${allItems.length})` },
      ...catOrder.map(([cid, clbl]) => ({
        id: cid,
        label: `${clbl} (${counts.get(cid) || 0})`,
      })),
    ];
    for (const b of buttons) {
      const el = document.createElement("button");
      el.type = "button";
      el.className = `filter-pill${activeItemCat === b.id ? " active" : ""}`;
      el.textContent = b.label;
      el.addEventListener("click", () => {
        if (activeItemCat !== b.id) activeItemFacets = {};
        activeItemCat = b.id;
        rosterPage = 0;
        renderFamilyFilters();
        renderRoster();
      });
      container.appendChild(el);
    }
    return;
  }

  if (activeTab === "spells") {
    const rankOrder = [
      ["apprentice", "Apprentice"],
      ["adept", "Adept"],
      ["archmage", "Archmage"],
      ["wizard", "Wizard"],
    ];
    const counts = new Map();
    for (const s of allSpells) {
      counts.set(s.rank, (counts.get(s.rank) || 0) + 1);
    }
    const buttons = [
      { id: "all", label: `All (${allSpells.length})` },
      ...rankOrder.map(([rid, rlbl]) => ({
        id: rid,
        label: `${rlbl} (${counts.get(rid) || 0})`,
      })),
    ];
    for (const b of buttons) {
      const el = document.createElement("button");
      el.type = "button";
      el.className = `filter-pill${activeSpellRank === b.id ? " active" : ""}`;
      el.textContent = b.label;
      el.addEventListener("click", () => {
        activeSpellRank = b.id;
        rosterPage = 0;
        renderFamilyFilters();
        renderRoster();
      });
      container.appendChild(el);
    }
    return;
  }

  const families = new Map();
  for (const m of allMonsters) {
    families.set(m.family, (families.get(m.family) || 0) + 1);
  }

  const buttons = [
    { id: "all", label: `All (${allMonsters.length})` },
    ...[...families.entries()].map(([fam, count]) => ({
      id: fam,
      label: `${fam.charAt(0).toUpperCase() + fam.slice(1)} (${count})`,
    })),
  ];

  for (const b of buttons) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = `filter-pill${activeFamily === b.id ? " active" : ""}`;
    el.textContent = b.label;
    el.addEventListener("click", () => {
      activeFamily = b.id;
      rosterPage = 0;
      renderFamilyFilters();
      renderRoster();
    });
    container.appendChild(el);
  }
}

function getFilteredMonsters() {
  const q = searchQuery.trim().toLowerCase();
  let list = allMonsters.filter((m) => {
    if (activeFamily !== "all" && m.family !== activeFamily) return false;
    if (!q) return true;
    const haystack = [
      m.name,
      m.id,
      m.family,
      m.description,
      ...(m.traits?.native_biomes || []),
      m.equipment?.weapon?.name || "",
      m.equipment?.shield?.name || "",
      m.equipment?.spell?.name || "",
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });

  if (sortMode === "hp-desc") {
    list = [...list].sort((a, b) => b.stats.max_hp - a.stats.max_hp);
  } else if (sortMode === "dmg-desc") {
    list = [...list].sort((a, b) => b.stats.damage_max - a.stats.damage_max);
  } else if (sortMode === "name-asc") {
    list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  }
  return list;
}

function getFilteredBiomes() {
  const q = searchQuery.trim().toLowerCase();
  if (!q) return allBiomes;
  return allBiomes.filter((b) => {
    const haystack = [
      b.name,
      b.id,
      b.climate,
      b.region,
      b.description,
      ...(b.landmarks || []).map((l) => l.name),
      ...(b.ores || []),
      ...(b.monsters || []).map((m) => m.name),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });
}

function getFilteredItems() {
  const q = searchQuery.trim().toLowerCase();
  return allItems.filter((it) => {
    if (activeItemCat !== "all" && it.category !== activeItemCat) return false;
    if (activeItemCat !== "all") {
      for (const [k, v] of Object.entries(activeItemFacets)) {
        if (itemFacetValue(it, k) !== v) return false;
      }
    }
    if (!q) return true;
    const p = it._prof;
    const haystack = [
      it.name,
      it.id,
      it.category,
      it.subtype,
      it.taxonomy_path,
      it.rarity,
      it.description,
      ...Object.entries(it.stats || {}).flat(),
      ...(p
        ? [
            p.biome,
            p.species || "",
            p.deposit_label || "",
            p.shape || "",
            ...(p.palette || []).map((x) => x.name || ""),
          ]
        : []),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });
}

function getFilteredSpells() {
  const q = searchQuery.trim().toLowerCase();
  return allSpells.filter((s) => {
    if (activeSpellRank !== "all" && s.rank !== activeSpellRank) return false;
    if (!q) return true;
    const haystack = [
      s.name,
      s.id,
      s.rank_label,
      s.school,
      s.effect_type,
      s.description || "",
      ...(s.casters || []).map((c) => c.name),
    ]
      .join(" ")
      .toLowerCase();
    return haystack.includes(q);
  });
}

function paginateItems(items) {
  const pagEl = document.getElementById("roster-pagination");
  const prevBtn = document.getElementById("btn-page-prev");
  const nextBtn = document.getElementById("btn-page-next");
  const indEl = document.getElementById("page-indicator");

  const total = items.length;
  const totalPages = Math.max(1, Math.ceil(total / ROSTER_PAGE_SIZE));
  if (rosterPage >= totalPages) rosterPage = totalPages - 1;
  if (rosterPage < 0) rosterPage = 0;

  const start = rosterPage * ROSTER_PAGE_SIZE;
  const slice = items.slice(start, start + ROSTER_PAGE_SIZE);

  if (pagEl) {
    pagEl.classList.toggle("hidden", total <= ROSTER_PAGE_SIZE);
    if (prevBtn) prevBtn.disabled = rosterPage <= 0;
    if (nextBtn) nextBtn.disabled = rosterPage >= totalPages - 1;
    if (indEl) {
      const from = total === 0 ? 0 : start + 1;
      const to = Math.min(total, start + slice.length);
      indEl.textContent = `Page ${rosterPage + 1} / ${totalPages}  (${from}–${to} of ${total})`;
    }
  }
  return slice;
}

function renderRoster() {
  const grid = document.getElementById("monster-grid");
  const empty = document.getElementById("empty-state");
  grid.innerHTML = "";

  if (activeTab === "items") {
    const filtered = getFilteredItems();
    empty.classList.toggle("hidden", filtered.length > 0);
    empty.textContent = "No items match your current filter. Try selecting another category.";

    for (const it of paginateItems(filtered)) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = `monster-card${it.id === selectedItemId ? " selected" : ""}`;
      card.setAttribute("role", "listitem");

      const p = it._prof;
      const dotHtml = p
        ? `<span class="status-dot dot-${p.profession}" data-tooltip="${it.subtype_label} · ${it.rarity_label}" aria-label="${it.subtype_label} · ${it.rarity_label}"></span>`
        : "";
      const titleHtml = p
        ? `<div class="card-title rarity-${p.rarity}" title="${it.rarity_label} ${it.subtype_label}">${it.name}</div>`
        : `<div class="card-title" style="color:rgb(${(it.rarity_rgb || [226, 232, 240]).join(",")})">${it.name}</div>`;
      card.innerHTML = `
        <div class="card-top">
          <div>
            ${titleHtml}
          </div>
          ${dotHtml}
        </div>
        <p class="card-desc">${it.description}</p>
      `;

      card.addEventListener("click", () => selectItem(it.id));
      grid.appendChild(card);
    }
    return;
  }

  if (activeTab === "biomes") {
    const filtered = getFilteredBiomes();
    empty.classList.toggle("hidden", filtered.length > 0);
    empty.textContent = "No biomes match your search. Try clearing the search box.";

    for (const b of paginateItems(filtered)) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = `monster-card${b.id === selectedBiomeId ? " selected" : ""}`;
      card.setAttribute("role", "listitem");

      card.innerHTML = `
        <div class="card-top">
          <div>
            <div class="card-title">${b.name}</div>
          </div>
        </div>
        <p class="card-desc">${b.description}</p>
      `;

      card.addEventListener("click", () => selectBiome(b.id));
      grid.appendChild(card);
    }
    return;
  }

  if (activeTab === "spells") {
    const filtered = getFilteredSpells();
    empty.classList.toggle("hidden", filtered.length > 0);
    empty.textContent = "No spells match this rank or search filter yet.";

    for (const s of paginateItems(filtered)) {
      const card = document.createElement("button");
      card.type = "button";
      card.className = `monster-card${s.id === selectedSpellId ? " selected" : ""}`;
      card.setAttribute("role", "listitem");

      const schoolLabel = s.school.charAt(0).toUpperCase() + s.school.slice(1);
      card.innerHTML = `
        <div class="card-top">
          <div>
            <div class="card-title">${s.name}</div>
          </div>
          <span class="status-dot dot-${s.school}" data-tooltip="${s.rank_label} · ${schoolLabel}" aria-label="${s.rank_label} · ${schoolLabel}"></span>
        </div>
        <p class="card-desc">${s.description || "No arcane notes recorded yet."}</p>
      `;

      card.addEventListener("click", () => selectSpell(s.id));
      grid.appendChild(card);
    }
    return;
  }

  const filtered = getFilteredMonsters();
  empty.classList.toggle("hidden", filtered.length > 0);
  empty.textContent = "No creatures match your current filter. Try clearing the search box.";

  for (const m of paginateItems(filtered)) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = `monster-card${m.id === selectedMonsterId ? " selected" : ""}`;
    card.setAttribute("role", "listitem");

    const isAggro = m.default_temperament === "aggressive";
    const nameTempClass = isAggro ? "name-aggressive" : "name-passive";
    const tempLabel = m.temperament_locked
      ? `Always ${isAggro ? "Aggressive" : "Passive"}`
      : isAggro
        ? "Aggressive"
        : "Passive";
    const familyLabel = m.family.charAt(0).toUpperCase() + m.family.slice(1);

    card.innerHTML = `
      <div class="card-top">
        <div>
          <div class="card-title ${nameTempClass}" title="${tempLabel}">${m.name}</div>
        </div>
        <span class="status-dot dot-${m.family}" data-tooltip="Family: ${familyLabel}" aria-label="Family: ${familyLabel}"></span>
      </div>
      <p class="card-desc">${m.description || "No field notes recorded yet."}</p>
    `;

    card.addEventListener("click", () => selectMonster(m.id));
    grid.appendChild(card);
  }
}

function renderWorldMapPins() {
  const pinsWrap = document.getElementById("world-map-pins");
  const tooltip = document.getElementById("world-map-tooltip");
  const tipTitle = document.getElementById("map-tip-title");
  const tipDesc = document.getElementById("map-tip-desc");
  if (!pinsWrap || !tooltip) return;

  pinsWrap.innerHTML = "";
  const biomeById = new Map(allBiomes.map((b) => [b.id, b]));

  const showTip = (pin, biome) => {
    tipTitle.textContent = biome.name || formatBiome(pin.id);
    tipDesc.textContent = biome.description || "Explore this region in mesa-adventure.";
    tooltip.classList.remove("hidden");

    // Position smartly so the hover modal stays cleanly inside the 16:9 frame
    const placeLeft = pin.x > 64;
    const placeAbove = pin.y > 62;
    tooltip.style.left = placeLeft ? "auto" : `${Math.min(pin.x + 2.4, 68)}%`;
    tooltip.style.right = placeLeft ? `${Math.min(100 - pin.x + 2.4, 68)}%` : "auto";
    tooltip.style.top = placeAbove ? "auto" : `${Math.min(pin.y + 3.2, 70)}%`;
    tooltip.style.bottom = placeAbove ? `${Math.min(100 - pin.y + 3.2, 70)}%` : "auto";
  };

  const hideTip = () => {
    tooltip.classList.add("hidden");
  };

  for (const pin of WORLD_MAP_PINS) {
    const biome = biomeById.get(pin.id);
    if (!biome) continue;

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "map-pin";
    btn.style.left = `${pin.x}%`;
    btn.style.top = `${pin.y}%`;
    if (pin.w) btn.style.width = `${pin.w}%`;
    if (pin.h) btn.style.height = `${pin.h}%`;
    btn.setAttribute("aria-label", `${biome.name}: click to view biome`);
    btn.dataset.biomeId = pin.id;

    btn.addEventListener("mouseenter", () => showTip(pin, biome));
    btn.addEventListener("focus", () => showTip(pin, biome));
    btn.addEventListener("mouseleave", hideTip);
    btn.addEventListener("blur", hideTip);
    btn.addEventListener("click", () => {
      hideTip();
      searchQuery = "";
      const searchEl = document.getElementById("search-input");
      if (searchEl) searchEl.value = "";
      const idx = allBiomes.findIndex((b) => b.id === pin.id);
      setActiveTab("biomes", { selectDefault: false });
      if (idx >= 0) {
        rosterPage = Math.floor(idx / ROSTER_PAGE_SIZE);
      }
      selectBiome(pin.id);
    });
    pinsWrap.appendChild(btn);
  }
}

function setActiveTab(tab, { selectDefault = true } = {}) {
  activeTab = tab;
  rosterPage = 0;
  document.getElementById("tab-monsters").classList.toggle("active", tab === "monsters");
  document.getElementById("tab-biomes").classList.toggle("active", tab === "biomes");
  document.getElementById("tab-spells").classList.toggle("active", tab === "spells");
  document.getElementById("tab-items").classList.toggle("active", tab === "items");
  document.getElementById("tab-map").classList.toggle("active", tab === "map");

  const isMap = tab === "map";
  document.getElementById("world-map-view").classList.toggle("hidden", !isMap);
  document.getElementById("main-layout").classList.toggle("hidden", isMap);
  if (isMap) {
    if (window.location.hash !== "#map") {
      history.replaceState(null, "", "#map");
    }
    return;
  }

  // Ensure Three.js canvas resizes cleanly when returning from World Map
  requestAnimationFrame(resizeRenderer);

  document.getElementById("family-filters").classList.toggle("hidden", tab === "biomes");
  document.getElementById("sort-select").classList.toggle("hidden", tab !== "monsters");
  document.getElementById("monster-details-wrap").classList.toggle("hidden", tab !== "monsters");
  document.getElementById("biome-details-wrap").classList.toggle("hidden", tab !== "biomes");
  document.getElementById("profession-details-wrap").classList.add("hidden");
  document.getElementById("spell-details-wrap").classList.toggle("hidden", tab !== "spells");
  document.getElementById("item-details-wrap").classList.toggle("hidden", tab !== "items");
  document.getElementById("detail-name").style.color = "";
  btnShiny.classList.add("hidden");

  const searchInput = document.getElementById("search-input");
  searchInput.placeholder =
    tab === "biomes"
      ? "Search biomes, landmarks, ores, monsters..."
      : tab === "spells"
        ? "Search spells, ranks, casters..."
        : tab === "items"
          ? "Search items, weapons, armor, fish, ores, herbs, potions..."
          : "Search monsters, biomes, weapons...";

  renderFamilyFilters();
  renderRoster();
  if (selectDefault) {
    if (tab === "biomes") {
      const target = selectedBiomeId || allBiomes[0]?.id;
      if (target) selectBiome(target);
    } else if (tab === "spells") {
      const target = selectedSpellId || allSpells[0]?.id;
      if (target) selectSpell(target);
    } else if (tab === "items") {
      const target = selectedItemId || allItems[0]?.id;
      if (target) selectItem(target);
    } else {
      const target = selectedMonsterId || allMonsters[0]?.id;
      if (target) selectMonster(target);
    }
  }
}

function selectMonster(id) {
  const m = allMonsters.find((x) => x.id === id);
  if (!m) return;
  if (activeTab !== "monsters") {
    setActiveTab("monsters", { selectDefault: false });
  }
  selectedMonsterId = id;

  // Update URL hash without scrolling
  if (window.location.hash !== `#${id}`) {
    history.replaceState(null, "", `#${id}`);
  }

  renderRoster();
  load3DModel(m.model, { isDiorama: false });

  // Header & badges
  const famBadge = document.getElementById("viewer-family-badge");
  famBadge.className = `badge ${familyClass(m.family)}`;
  famBadge.textContent = m.family;

  const partsBadgeM = document.getElementById("viewer-parts-badge");
  partsBadgeM.classList.remove("hidden");
  partsBadgeM.textContent = `${m.part_count} 3D parts`;
  const detailNameEl = document.getElementById("detail-name");
  detailNameEl.textContent = m.name;
  detailNameEl.className = m.default_temperament === "aggressive" ? "name-aggressive" : "name-passive";
  document.getElementById("detail-id").textContent = m.id;
  document.querySelector(".hp-callout")?.classList.remove("hidden");
  document.getElementById("detail-region-badge")?.classList.add("hidden");
  document.getElementById("detail-callout-label").textContent = "MAX HP";
  document.getElementById("detail-hp").textContent = m.stats.max_hp;
  document.getElementById("detail-description").textContent =
    m.description || "No field notes recorded yet.";

  const tempEl = document.getElementById("detail-temperament");
  tempEl.className = "temp-pill hidden";
  tempEl.textContent = "";

  // Stats grid
  const statsContainer = document.getElementById("detail-stats");
  const statItems = [
    { label: "Attack Damage", val: formatDamage(m.stats), pct: (m.stats.damage_max / statMaxes.damage_max) * 100 },
    { label: "Move Speed", val: `${m.stats.move_speed} u/s`, pct: (m.stats.move_speed / statMaxes.move_speed) * 100 },
    { label: "Sight Range", val: `${m.stats.sight_range} u`, pct: (m.stats.sight_range / statMaxes.sight_range) * 100 },
    { label: "Attack Range", val: `${m.stats.attack_range} u`, pct: (m.stats.attack_range / statMaxes.attack_range) * 100 },
    { label: "Attack Cooldown", val: `${m.stats.attack_cooldown} s`, pct: (m.stats.attack_cooldown / statMaxes.attack_cooldown) * 100 },
    { label: "Leash Range", val: `${m.stats.leash_range} u`, pct: Math.min(100, (m.stats.leash_range / 28) * 100) },
  ];

  statsContainer.innerHTML = statItems
    .map(
      (s) => `
      <div class="stat-row">
        <div class="stat-head">
          <span class="stat-label">${s.label}</span>
          <span class="stat-val">${s.val}</span>
        </div>
        <div class="stat-bar-track">
          <div class="stat-bar-fill" style="width:${Math.max(4, Math.min(100, s.pct))}%"></div>
        </div>
      </div>`
    )
    .join("");

  // Equipment & Spells
  const equipSec = document.getElementById("equipment-section");
  const equipList = document.getElementById("detail-equipment");
  const equipRows = [];
  if (m.equipment?.weapon) {
    const w = m.equipment.weapon;
    equipRows.push(`
      <div class="equip-item">
        <div>
          <div class="equip-name">⚔️ ${w.name}</div>
          <div class="equip-sub">${w.category} · ${w.damage_type} · reach ${w.reach}u</div>
        </div>
        <span class="stat-val">${w.min_damage}–${w.max_damage} DMG</span>
      </div>`);
  }
  if (m.equipment?.shield) {
    const sh = m.equipment.shield;
    equipRows.push(`
      <div class="equip-item">
        <div>
          <div class="equip-name">🛡️ ${sh.name}</div>
          <div class="equip-sub">Frontal block mitigation</div>
        </div>
        <span class="stat-val">-${sh.block_reduction} DMG</span>
      </div>`);
  }
  const monsterSpells = m.equipment?.spells || (m.equipment?.spell ? [m.equipment.spell] : []);
  for (const sp of monsterSpells) {
    let badgeVal = "";
    if (sp.effect_type === "buff") {
      badgeVal = sp.buff_duration ? `${sp.buff_duration}s BUFF` : "BUFF";
    } else if (sp.effect_type === "debuff") {
      badgeVal = sp.buff_duration ? `${sp.buff_duration}s DEBUFF` : "DEBUFF";
    } else if (sp.effect_type === "healing") {
      badgeVal = `+${sp.healing_min || 1}–${sp.healing_max || 1} HP`;
    } else if (sp.effect_type === "regen") {
      badgeVal = sp.buff_duration ? `${sp.buff_duration}s REGEN` : "REGEN";
    } else if (sp.school === "hazard" || sp.school === "channeled") {
      badgeVal = `${sp.min_damage === sp.max_damage ? sp.max_damage : `${sp.min_damage}–${sp.max_damage}`} DMG/s`;
    } else {
      badgeVal = `${sp.min_damage === sp.max_damage ? sp.max_damage : `${sp.min_damage}–${sp.max_damage}`} DMG`;
    }
    const knownSpell = allSpells.find((x) => x.id === sp.id || x.name === sp.name);
    if (knownSpell) {
      equipRows.push(`
        <button type="button" class="equip-item clickable" data-spell-id="${knownSpell.id}" title="View ${knownSpell.name} in Spells">
          <div>
            <div class="equip-name">✨ ${sp.name}</div>
            <div class="equip-sub">Range ${sp.cast_range}u · ${sp.cooldown}s CD${sp.max_charges ? ` · ${sp.max_charges} charges` : ""}</div>
          </div>
          <span class="stat-val">${badgeVal}</span>
        </button>`);
    } else {
      equipRows.push(`
        <div class="equip-item">
          <div>
            <div class="equip-name">✨ ${sp.name}</div>
            <div class="equip-sub">Range ${sp.cast_range}u · ${sp.cooldown}s CD${sp.max_charges ? ` · ${sp.max_charges} charges` : ""}</div>
          </div>
          <span class="stat-val">${badgeVal}</span>
        </div>`);
    }
  }
  equipList.innerHTML = equipRows.join("");
  equipList.querySelectorAll("button.equip-item[data-spell-id]").forEach((btn) => {
    btn.addEventListener("click", () => selectSpell(btn.dataset.spellId));
  });
  equipSec.classList.toggle("hidden", equipRows.length === 0);

  // Traits & Biomes (clickable if biome exists in Biomes tab!)
  const traitsEl = document.getElementById("detail-traits");
  traitsEl.innerHTML = "";
  const biomes = m.traits?.native_biomes || [];
  if (biomes.length > 0) {
    for (const bId of biomes) {
      const knownBiome = allBiomes.find((x) => x.id === bId);
      const chip = document.createElement(knownBiome ? "button" : "span");
      if (knownBiome) chip.type = "button";
      chip.className = `trait-chip biome${knownBiome ? " clickable" : ""}`;
      chip.textContent = `🗺️ ${knownBiome ? knownBiome.name : formatBiome(bId)}`;
      if (knownBiome) {
        chip.title = `View ${knownBiome.name} in Biomes`;
        chip.addEventListener("click", () => selectBiome(bId));
      }
      traitsEl.appendChild(chip);
    }
  } else {
    const chip = document.createElement("span");
    chip.className = "trait-chip";
    chip.textContent = "🗺️ Various Biomes";
    traitsEl.appendChild(chip);
  }

  const indoorChip = document.createElement("span");
  indoorChip.className = "trait-chip";
  indoorChip.textContent = m.traits?.indoor_allowed ? "🏛️ Indoors & Outdoors" : "🌲 Outdoors Only";
  traitsEl.appendChild(indoorChip);

  if (m.traits?.can_cast_magic) {
    const magicChip = document.createElement("span");
    magicChip.className = "trait-chip magic";
    magicChip.textContent = "✨ Spellcaster";
    traitsEl.appendChild(magicChip);
  }
  const elemLabel = (e) => e.charAt(0).toUpperCase() + e.slice(1);
  for (const w of m.weaknesses || []) {
    const chip = document.createElement("span");
    chip.className = "trait-chip magic";
    chip.textContent = `⚠️ Weak: ${elemLabel(w.element)} ×${w.multiplier}`;
    traitsEl.appendChild(chip);
  }
  for (const r of m.resistances || []) {
    const chip = document.createElement("span");
    chip.className = "trait-chip";
    chip.textContent = `🛡️ Resists: ${elemLabel(r.element)} ×${r.multiplier}`;
    traitsEl.appendChild(chip);
  }
  if (m.traits?.aquatic) {
    const aqChip = document.createElement("span");
    aqChip.className = "trait-chip biome";
    aqChip.textContent = "🌊 Aquatic";
    traitsEl.appendChild(aqChip);
  }

  // Paint Palette swatches in the right-hand inspector
  const paletteSec = document.getElementById("palette-section");
  const paletteEl = document.getElementById("detail-palette");
  const palette = Array.isArray(m.palette) && m.palette.length > 0 ? m.palette : extractPalette(m.model);
  paletteEl.innerHTML = renderSwatches(palette);
  paletteSec.classList.toggle("hidden", palette.length === 0);
}

function selectBiome(id) {
  const b = allBiomes.find((x) => x.id === id);
  if (!b) return;
  if (activeTab !== "biomes") {
    setActiveTab("biomes", { selectDefault: false });
  }
  selectedBiomeId = id;

  if (window.location.hash !== `#biome:${id}`) {
    history.replaceState(null, "", `#biome:${id}`);
  }

  renderRoster();
  load3DModel(b.model, { isDiorama: true, skyColors: b.atmosphere });

  const famBadge = document.getElementById("viewer-family-badge");
  famBadge.className = "badge hidden";
  famBadge.textContent = "";

  const partsBadgeB = document.getElementById("viewer-parts-badge");
  partsBadgeB.classList.remove("hidden");
  partsBadgeB.textContent = `${b.part_count} 3D parts`;
  const detailNameEl = document.getElementById("detail-name");
  detailNameEl.textContent = b.name;
  detailNameEl.className = "";
  document.getElementById("detail-id").textContent = b.id;
  document.querySelector(".hp-callout")?.classList.remove("hidden");
  document.getElementById("detail-callout-label").textContent = "COORDINATES";
  document.getElementById("detail-hp").textContent = `${b.coordinates.x}, ${b.coordinates.z}`;
  const regionBadge = document.getElementById("detail-region-badge");
  if (regionBadge) {
    regionBadge.textContent = formatCompassFull(b);
    regionBadge.classList.remove("hidden");
  }
  document.getElementById("detail-description").textContent = b.description;

  const tempEl = document.getElementById("detail-temperament");
  tempEl.className = "temp-pill hidden";
  tempEl.textContent = "";

  // Paint Palette swatches directly below the biome badges
  const paletteSec = document.getElementById("palette-section");
  const paletteEl = document.getElementById("detail-palette");
  const biomePalette = b.palette || [];
  paletteEl.innerHTML = renderSwatches(biomePalette);
  paletteSec.classList.toggle("hidden", biomePalette.length === 0);

  // Landmarks (enterable tombs/dungeons & buildings only)
  const lmEl = document.getElementById("biome-landmarks");
  const landmarks = b.landmarks || [];
  lmEl.innerHTML = landmarks.length
    ? landmarks
        .map((l) => `<span class="trait-chip">${l.kind === "tomb" ? "⚔️" : "🏛️"} ${l.name}</span>`)
        .join("")
    : `<span class="trait-chip">No enterable landmarks</span>`;

  // Native Monsters (clickable -> jumps to Monsters tab!)
  const monEl = document.getElementById("biome-monsters");
  monEl.innerHTML = "";
  const nativeMons = b.monsters || [];
  if (nativeMons.length > 0) {
    for (const ref of nativeMons) {
      const mObj = allMonsters.find((x) => x.id === ref.id);
      const isAggro = mObj?.default_temperament === "aggressive";
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `trait-chip clickable ${isAggro ? "name-aggressive" : "name-passive"}`;
      btn.textContent = `${ref.name} →`;
      btn.title = `Inspect ${ref.name} in Monsters`;
      btn.addEventListener("click", () => selectMonster(ref.id));
      monEl.appendChild(btn);
    }
  } else {
    const emptyChip = document.createElement("span");
    emptyChip.className = "trait-chip";
    emptyChip.textContent = "Peaceful zone (no native spawns)";
    monEl.appendChild(emptyChip);
  }

  // Ores
  const oresEl = document.getElementById("biome-ores");
  const ores = b.ores || [];
  oresEl.innerHTML = ores.length
    ? ores.map((o) => `<span class="trait-chip ore">⛏️ ${formatBiome(o)}</span>`).join("")
    : `<span class="trait-chip">No surface ore deposits</span>`;

  // Atmosphere & Coordinates
  const atmoEl = document.getElementById("biome-atmosphere");
  const atmo = b.atmosphere || {};
  const [zr, zg, zb] = atmo.sky_zenith || [60, 110, 190];
  const [hr, hg, hb] = atmo.sky_horizon || [190, 210, 230];
  const zenithLabel = atmo.sky_zenith_paint ? `Sky Zenith: ${atmo.sky_zenith_paint}` : "Sky Zenith";
  const horizonLabel = atmo.sky_horizon_paint ? `Sky Horizon: ${atmo.sky_horizon_paint}` : "Sky Horizon";
  atmoEl.innerHTML = `
    <div class="atmo-box">
      <span class="stat-label">Coordinates</span>
      <span class="stat-val">(${b.coordinates?.x ?? 0}, ${b.coordinates?.z ?? 0})</span>
    </div>
    <div class="atmo-box">
      <span class="stat-label">Visibility</span>
      <span class="stat-val">${atmo.fog_near ?? 40}–${atmo.fog_far ?? 130}u</span>
    </div>
    <div class="atmo-box">
      <span class="stat-label">Midday Sky</span>
      <span class="card-swatches">
        <span class="swatch" style="background:rgb(${zr},${zg},${zb})" data-tooltip="${zenithLabel}" title="${zenithLabel}" aria-label="${zenithLabel}"></span>
        <span class="swatch" style="background:rgb(${hr},${hg},${hb})" data-tooltip="${horizonLabel}" title="${horizonLabel}" aria-label="${horizonLabel}"></span>
      </span>
    </div>
    <div class="atmo-box">
      <span class="stat-label">Biome Palette</span>
      <span class="card-swatches">
        ${renderSwatches(b.palette)}
      </span>
    </div>
  `;
}

function selectProfession(id, { keepShiny = false } = {}) {
  const it = allItems.find((x) => x.id === id && x._prof);
  if (!it) return;
  if (activeItemCat !== "profession") {
    activeItemCat = "profession";
    activeItemFacets = {};
    if (activeTab === "items") renderFamilyFilters();
  }
  selectItem(id, { keepShiny });
}

function renderProfessionDetails(p, { keepShiny = false } = {}) {
  if (!keepShiny && selectedProfId !== p.id) {
    showShinyVariant = false;
  }
  selectedProfId = p.id;

  const activeModel = showShinyVariant && p.shiny_model ? p.shiny_model : p.model;
  const activePalette = showShinyVariant && p.shiny_palette ? p.shiny_palette : p.palette;
  load3DModel(activeModel, { isDiorama: false });

  btnShiny.classList.remove("hidden");
  btnShiny.classList.toggle("active", showShinyVariant);
  const variantWord =
    p.profession === "cooking" || p.profession === "forging"
      ? "Masterwork"
      : p.profession === "alchemy"
        ? "Quintessence"
        : "Shiny";
  btnShiny.textContent = showShinyVariant ? `✨ ${variantWord}: ON` : `✨ ${variantWord}`;

  const famBadge = document.getElementById("viewer-family-badge");
  famBadge.className = `badge ${
    p.profession === "mining" || p.profession === "forging"
      ? "fam-humanoid"
      : p.profession === "herbalism"
        ? "fam-herbalism"
        : p.profession === "cooking"
          ? "fam-cooking"
          : p.profession === "alchemy"
            ? "fam-alchemy"
            : "fam-aquatic"
  }`;
  famBadge.textContent =
    p.profession === "mining"
      ? "⛏️ Mining"
      : p.profession === "forging"
        ? "🔨 Forging"
        : p.profession === "herbalism"
          ? "🌿 Herbalism"
          : p.profession === "cooking"
            ? "🍲 Cooking"
            : p.profession === "alchemy"
              ? "⚗️ Alchemy"
              : "🎣 Fishing";

  const partsBadgeP = document.getElementById("viewer-parts-badge");
  partsBadgeP.classList.remove("hidden");
  partsBadgeP.textContent = `${p.part_count} 3D parts`;
  const detailNameEl = document.getElementById("detail-name");
  detailNameEl.textContent = showShinyVariant ? `✨ ${variantWord} ${p.name}` : p.name;
  detailNameEl.className = `rarity-${p.rarity}`;
  detailNameEl.style.color = "";
  document.getElementById("detail-id").textContent = p.id;
  document.querySelector(".hp-callout")?.classList.add("hidden");
  document.getElementById("detail-region-badge")?.classList.add("hidden");
  document.getElementById("detail-description").textContent =
    p.description || "No field notes recorded yet.";

  const tempEl = document.getElementById("detail-temperament");
  tempEl.className = `temp-pill rarity-pill-${p.rarity}`;
  tempEl.textContent = p.rarity.charAt(0).toUpperCase() + p.rarity.slice(1);

  const paletteSec = document.getElementById("palette-section");
  const paletteEl = document.getElementById("detail-palette");
  paletteEl.innerHTML = renderSwatches(activePalette || []);
  paletteSec.classList.toggle("hidden", !(activePalette && activePalette.length));

  const specsEl = document.getElementById("prof-specs");
  const extraLabel =
    p.profession === "mining"
      ? "Deposit Node"
      : p.profession === "herbalism"
        ? "Species"
        : p.profession === "cooking" || p.profession === "alchemy" || p.profession === "forging"
          ? "Recipe"
          : "Active Time";
  const extraVal =
    p.profession === "mining"
      ? p.deposit_label || formatBiome(p.deposit_type || "ore")
      : p.profession === "herbalism"
        ? p.species || "Botanical"
        : p.profession === "cooking" || p.profession === "alchemy" || p.profession === "forging"
          ? p.recipe || "Fish + herbs"
          : (p.active_phases || ["ANY"]).join(", ");
  specsEl.innerHTML = `
    <div class="atmo-box">
      <span class="stat-label">${p.measure_label || "Size"}</span>
      <span class="stat-val">${p.min_measure}–${p.max_measure} ${p.measure_unit || ""}</span>
    </div>
    <div class="atmo-box">
      <span class="stat-label">${extraLabel}</span>
      <span class="stat-val">${extraVal}</span>
    </div>
    <div class="atmo-box">
      <span class="stat-label">Form</span>
      <span class="stat-val">${formatBiome(p.shape || "specimen")}</span>
    </div>
    <div class="atmo-box">
      <span class="stat-label">Variant</span>
      <span class="stat-val">${showShinyVariant ? `✨ ${variantWord}` : "Standard"}</span>
    </div>
  `;

  const habEl = document.getElementById("prof-habitat");
  habEl.innerHTML = "";
  const knownBiome = allBiomes.find((x) => x.id === p.biome);
  const chip = document.createElement(knownBiome ? "button" : "span");
  if (knownBiome) chip.type = "button";
  chip.className = `trait-chip biome${knownBiome ? " clickable" : ""}`;
  chip.textContent = `🗺️ ${knownBiome ? knownBiome.name : formatBiome(p.biome)}`;
  if (knownBiome) {
    chip.title = `View ${knownBiome.name} in Biomes`;
    chip.addEventListener("click", () => selectBiome(p.biome));
  }
  habEl.appendChild(chip);
}

function selectSpell(id) {
  const s = allSpells.find((x) => x.id === id);
  if (!s) return;
  if (activeTab !== "spells") {
    setActiveTab("spells", { selectDefault: false });
  }
  selectedSpellId = id;

  if (window.location.hash !== `#spell:${id}`) {
    history.replaceState(null, "", `#spell:${id}`);
  }

  renderRoster();
  load3DModel(s.model, { isDiorama: false });

  btnShiny.classList.add("hidden");

  const famBadge = document.getElementById("viewer-family-badge");
  famBadge.className = "badge fam-generic";
  famBadge.textContent = s.rank_label;

  const partsBadgeS = document.getElementById("viewer-parts-badge");
  partsBadgeS.classList.add("hidden");
  partsBadgeS.textContent = "";

  const detailNameEl = document.getElementById("detail-name");
  detailNameEl.textContent = s.name;
  detailNameEl.className = "";
  document.getElementById("detail-id").textContent = s.id;

  const callout = document.querySelector(".hp-callout");
  if (callout) callout.classList.remove("hidden");
  document.getElementById("detail-region-badge")?.classList.add("hidden");

  const fmtDur = (sec) => {
    const n = Number(sec || 0);
    if (n >= 60 && n % 60 === 0) return `${Math.round(n / 60)} min`;
    return `${n}s`;
  };
  const st = s.stats || {};
  if (s.effect_type === "healing") {
    document.getElementById("detail-callout-label").textContent = "HEAL";
    document.getElementById("detail-hp").textContent =
      st.healing_min === st.healing_max ? `+${st.healing_max}` : `+${st.healing_min}–${st.healing_max}`;
  } else if (s.effect_type === "regen") {
    document.getElementById("detail-callout-label").textContent = "REGEN";
    document.getElementById("detail-hp").textContent = fmtDur(st.buff_duration);
  } else if (s.effect_type === "buff") {
    document.getElementById("detail-callout-label").textContent = "DURATION";
    document.getElementById("detail-hp").textContent = fmtDur(st.buff_duration);
  } else if (s.effect_type === "debuff") {
    document.getElementById("detail-callout-label").textContent = "DURATION";
    document.getElementById("detail-hp").textContent = fmtDur(st.buff_duration);
  } else if (s.effect_type === "unwind") {
    document.getElementById("detail-callout-label").textContent = "EFFECT";
    document.getElementById("detail-hp").textContent = "REWIND";
  } else {
    document.getElementById("detail-callout-label").textContent = "DAMAGE";
    document.getElementById("detail-hp").textContent =
      st.damage_min === st.damage_max ? `${st.damage_max}` : `${st.damage_min}–${st.damage_max}`;
    if (!(Number(st.damage_max) > 0) && callout) callout.classList.add("hidden");
  }

  document.getElementById("detail-description").textContent =
    s.description || "No arcane field notes recorded yet.";

  const tempEl = document.getElementById("detail-temperament");
  tempEl.className = `temp-pill rank-pill-${s.rank}`;
  tempEl.textContent = `${s.rank_label} · Tier ${s.rank_tier}`;

  const paletteSec = document.getElementById("palette-section");
  const paletteEl = document.getElementById("detail-palette");
  paletteEl.innerHTML = renderSwatches(s.palette || []);
  paletteSec.classList.toggle("hidden", !(s.palette && s.palette.length));

  const spellStatsEl = document.getElementById("spell-stats");
  const statRows = [];
  if (s.element) {
    statRows.push({ label: "Element", val: s.element.charAt(0).toUpperCase() + s.element.slice(1), pct: 100 });
  }
  if (s.effect_type === "buff") {
    statRows.push({ label: "Damage Bonus", val: `+${st.damage_bonus}`, pct: Math.min(100, (st.damage_bonus / 6) * 100) });
    statRows.push({ label: "Speed Boost", val: `${st.speed_multiplier}x`, pct: Math.min(100, ((st.speed_multiplier - 1.0) / 0.8) * 100) });
    statRows.push({ label: "Duration", val: fmtDur(st.buff_duration), pct: Math.min(100, (st.buff_duration / 600) * 100) });
    if (st.persistent_fx) {
      statRows.push({ label: "Aura Animation", val: "Persistent", pct: 100 });
    }
  } else if (s.effect_type === "debuff") {
    statRows.push({
      label: "Movement",
      val: st.speed_multiplier === 0 ? "Frozen (0x)" : `${st.speed_multiplier}x`,
      pct: st.speed_multiplier === 0 ? 100 : Math.min(100, (1.0 - st.speed_multiplier) * 100),
    });
    statRows.push({ label: "Duration", val: fmtDur(st.buff_duration), pct: Math.min(100, (st.buff_duration / 15) * 100) });
    if (st.max_uses > 0) {
      statRows.push({ label: "Charges", val: `${st.max_uses}`, pct: Math.min(100, (st.max_uses / 12) * 100) });
    }
  } else if (s.effect_type === "unwind") {
    if (st.max_uses > 0) {
      statRows.push({ label: "Charges", val: `${st.max_uses}`, pct: Math.min(100, (st.max_uses / 12) * 100) });
    }
  } else if (s.effect_type === "healing") {
    statRows.push({ label: "Healing", val: `+${st.healing_min}–${st.healing_max} HP`, pct: Math.min(100, (st.healing_max / 12) * 100) });
    statRows.push({ label: "Cast Bars", val: `${st.cast_fx_duration || 1.6}s`, pct: 45 });
  } else if (s.effect_type === "regen") {
    statRows.push({ label: "Regen Tick", val: `+${st.regen_tick_hp || 1} HP / ${st.regen_tick_interval || 4}s`, pct: 65 });
    statRows.push({ label: "Duration", val: fmtDur(st.buff_duration), pct: Math.min(100, (st.buff_duration / 600) * 100) });
    if (st.persistent_fx) {
      statRows.push({ label: "Aura Animation", val: "Persistent", pct: 100 });
    }
  } else if (s.school === "hazard") {
    const dmgText = st.damage_min === st.damage_max ? `${st.damage_max}` : `${st.damage_min}–${st.damage_max}`;
    const dType = st.damage_type ? st.damage_type.charAt(0).toUpperCase() + st.damage_type.slice(1) : "Shadow";
    statRows.push({ label: "Damage / Sec", val: `${dmgText} ${dType} / ${st.tick_interval || 1}s`, pct: Math.min(100, (st.damage_max / 6) * 100) });
    statRows.push({ label: "Zone Radius", val: `${st.zone_radius || 2.4} u`, pct: Math.min(100, ((st.zone_radius || 2.4) / 5) * 100) });
    statRows.push({ label: "Duration", val: fmtDur(st.buff_duration), pct: Math.min(100, (st.buff_duration / 20) * 100) });
  } else if (s.school === "channeled") {
    const dmgText = st.damage_min === st.damage_max ? `${st.damage_max}` : `${st.damage_min}–${st.damage_max}`;
    const dType = st.damage_type ? st.damage_type.charAt(0).toUpperCase() + st.damage_type.slice(1) : "Lightning";
    statRows.push({ label: "Damage / Sec", val: `${dmgText} ${dType} / ${st.tick_interval || 1}s`, pct: Math.min(100, (st.damage_max / 6) * 100) });
    statRows.push({ label: "Channel Time", val: fmtDur(st.buff_duration), pct: Math.min(100, (st.buff_duration / 10) * 100) });
  } else {
    const dmgText = st.damage_min === st.damage_max ? `${st.damage_max}` : `${st.damage_min}–${st.damage_max}`;
    const hasDamage = Number(st.damage_max) > 0;
    if (hasDamage) {
      statRows.push({ label: "Damage", val: dmgText, pct: Math.min(100, (st.damage_max / 8) * 100) });
    }
    if (Number(st.ko_chance) > 0) {
      statRows.push({ label: "KO Chance", val: `${st.ko_chance}%`, pct: Math.min(100, Number(st.ko_chance)) });
    }
    if (hasDamage && s.school === "projectile" && Number(st.projectile_speed) > 0) {
      statRows.push({ label: "Bolt Speed", val: `${st.projectile_speed} u/s`, pct: Math.min(100, (st.projectile_speed / 16) * 100) });
    }
  }
  statRows.push({ label: "Cast Range", val: `${st.cast_range} u`, pct: Math.min(100, (st.cast_range / 20) * 100) });
  statRows.push({ label: "Cooldown", val: `${st.cooldown}s`, pct: Math.min(100, (st.cooldown / 12) * 100) });
  statRows.push({ label: "Targeting", val: s.target_label || "Hostile Target", pct: s.target_type === "allies" || s.target_type === "self_or_allies" ? 100 : 60 });
  if (st.max_uses > 0 && (s.school === "projectile" || s.school === "hazard" || s.school === "channeled")) {
    statRows.push({ label: "Charges", val: `${st.max_uses}`, pct: Math.min(100, (st.max_uses / 12) * 100) });
  }

  spellStatsEl.innerHTML = statRows
    .map(
      (r) => `
      <div class="stat-box">
        <div class="stat-row">
          <span class="stat-label">${r.label}</span>
          <span class="stat-val">${r.val}</span>
        </div>
        <div class="stat-bar"><div class="stat-fill" style="width:${Math.max(8, r.pct)}%"></div></div>
      </div>
    `
    )
    .join("");

  const castersEl = document.getElementById("spell-casters");
  castersEl.innerHTML = "";
  for (const c of s.casters || []) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "trait-chip clickable";
    btn.textContent = `Caster: ${c.name}`;
    btn.title = `View ${c.name} in Monsters`;
    btn.addEventListener("click", () => selectMonster(c.id));
    castersEl.appendChild(btn);
  }
  for (const t of s.targets || []) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "trait-chip biome clickable";
    btn.textContent = `Target: ${t.name}`;
    btn.title = `View affected target ${t.name} in Monsters`;
    btn.addEventListener("click", () => selectMonster(t.id));
    castersEl.appendChild(btn);
  }
}

function selectItem(id, { keepShiny = false } = {}) {
  const it = allItems.find((x) => x.id === id);
  if (!it) return;
  if (activeTab !== "items") {
    setActiveTab("items", { selectDefault: false });
  }
  selectedItemId = id;

  if (window.location.hash !== `#item:${id}`) {
    history.replaceState(null, "", `#item:${id}`);
  }

  renderRoster();

  if (it._prof) {
    document.getElementById("item-details-wrap").classList.add("hidden");
    document.getElementById("profession-details-wrap").classList.remove("hidden");
    renderProfessionDetails(it._prof, { keepShiny });
    return;
  }

  selectedProfId = null;
  showShinyVariant = false;
  document.getElementById("profession-details-wrap").classList.add("hidden");
  document.getElementById("item-details-wrap").classList.remove("hidden");
  load3DModel(it.model, { isDiorama: false });

  btnShiny.classList.add("hidden");

  const famBadge = document.getElementById("viewer-family-badge");
  famBadge.className = `badge item-rarity-${it.rarity}`;
  famBadge.textContent = it.rarity_label;

  const partsBadgeI = document.getElementById("viewer-parts-badge");
  partsBadgeI.classList.remove("hidden");
  partsBadgeI.textContent = `${it.part_count} 3D parts`;

  const detailNameEl = document.getElementById("detail-name");
  detailNameEl.textContent = it.name;
  detailNameEl.className = "";
  detailNameEl.style.color = `rgb(${(it.rarity_rgb || [226, 232, 240]).join(",")})`;
  document.getElementById("detail-id").textContent = it.id;

  const callout = document.querySelector(".hp-callout");
  if (callout) callout.classList.remove("hidden");
  document.getElementById("detail-region-badge")?.classList.add("hidden");
  document.getElementById("detail-callout-label").textContent = "VALUE";
  document.getElementById("detail-hp").textContent = it.value_label || "—";

  document.getElementById("detail-description").textContent =
    it.description || "No field appraisal recorded yet.";

  const tempEl = document.getElementById("detail-temperament");
  tempEl.className = `temp-pill item-rarity-${it.rarity}`;
  tempEl.textContent = it.rarity_label;

  const paletteSec = document.getElementById("palette-section");
  const paletteEl = document.getElementById("detail-palette");
  paletteEl.innerHTML = renderSwatches(it.palette || []);
  paletteSec.classList.toggle("hidden", !(it.palette && it.palette.length));

  const itemStatsEl = document.getElementById("item-stats");
  const statEntries = Object.entries(it.stats || {});
  itemStatsEl.innerHTML = statEntries
    .map(
      ([k, v]) => `
      <div class="atmo-box">
        <span class="atmo-label">${k}</span>
        <span class="atmo-val">${v}</span>
      </div>
    `
    )
    .join("");

  const traitsEl = document.getElementById("item-traits");
  traitsEl.innerHTML = "";
  for (const [label, cls] of [
    [it.taxonomy_path, "trait-chip"],
    [`Rarity: ${it.rarity_label}`, `trait-chip item-rarity-${it.rarity}`],
    [`Value: ${it.value_label}`, "trait-chip ore"],
  ]) {
    const chip = document.createElement("span");
    chip.className = cls;
    chip.textContent = label;
    traitsEl.appendChild(chip);
  }
}

// ---------------------------------------------------------------------------
// Wire controls & boot
// ---------------------------------------------------------------------------
document.getElementById("tab-monsters").addEventListener("click", () => setActiveTab("monsters"));
document.getElementById("tab-biomes").addEventListener("click", () => setActiveTab("biomes"));
document.getElementById("tab-spells").addEventListener("click", () => setActiveTab("spells"));
document.getElementById("tab-items").addEventListener("click", () => setActiveTab("items"));
document.getElementById("tab-map").addEventListener("click", () => setActiveTab("map"));

document.getElementById("search-input").addEventListener("input", (e) => {
  searchQuery = e.target.value;
  rosterPage = 0;
  renderRoster();
});

document.getElementById("sort-select").addEventListener("change", (e) => {
  sortMode = e.target.value;
  rosterPage = 0;
  renderRoster();
});

document.getElementById("btn-page-prev").addEventListener("click", () => {
  if (rosterPage > 0) {
    rosterPage -= 1;
    renderRoster();
  }
});

document.getElementById("btn-page-next").addEventListener("click", () => {
  rosterPage += 1;
  renderRoster();
});

async function init() {
  try {
    const res = await fetch("./data.json", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    allMonsters = (data.monsters || []).filter((m) => m.family !== "destructible");
    allBiomes = data.biomes || [];
    allProfessions = data.professions || [];
    allSpells = data.spells || [];
    allItems = [...(data.items || []), ...allProfessions.map(professionToItem)];
    statMaxes = computeStatMaxes(allMonsters);

    document.getElementById("monster-count-pill").textContent = allMonsters.length;
    document.getElementById("biome-count-pill").textContent = allBiomes.length;
    document.getElementById("spell-count-pill").textContent = allSpells.length;
    document.getElementById("item-count-pill").textContent = allItems.length;
    document.getElementById("generated-at").textContent = data.generated_at
      ? new Date(data.generated_at).toLocaleString()
      : "—";

    renderFamilyFilters();
    renderRoster();
    renderWorldMapPins();

    const hash = window.location.hash.replace(/^#/, "");
    if (hash === "map") {
      setActiveTab("map");
    } else if (hash.startsWith("spell:")) {
      const sid = hash.slice(6);
      const targetSpell = allSpells.find((s) => s.id === sid) || allSpells[0];
      if (targetSpell) selectSpell(targetSpell.id);
    } else if (hash.startsWith("item:")) {
      const iid = hash.slice(5);
      const targetItem = allItems.find((x) => x.id === iid) || allItems[0];
      if (targetItem) selectItem(targetItem.id);
    } else if (hash.startsWith("biome:")) {
      const bid = hash.slice(6);
      const targetBiome = allBiomes.find((b) => b.id === bid) || allBiomes[0];
      if (targetBiome) selectBiome(targetBiome.id);
    } else if (hash.startsWith("prof:")) {
      const pid = hash.slice(5);
      const targetProf = allProfessions.find((p) => p.id === pid) || allProfessions[0];
      if (targetProf) selectProfession(targetProf.id);
    } else {
      const initial = allMonsters.find((m) => m.id === hash) || allMonsters[0];
      if (initial) selectMonster(initial.id);
    }
  } catch (err) {
    console.error("Failed to load data.json:", err);
    document.getElementById("detail-name").textContent = "Could not load data.json";
    document.getElementById("detail-description").textContent =
      "If you opened index.html directly via file://, run a local server instead:\n\npython -m http.server -d wiki 8000\n\nThen open http://localhost:8000";
  }
}

init();
