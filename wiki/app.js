import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

// ---------------------------------------------------------------------------
// State
// ---------------------------------------------------------------------------
let allMonsters = [];
let statMaxes = {};
let activeFamily = "all";
let searchQuery = "";
let sortMode = "default";
let selectedId = null;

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

function loadMonsterModel(monster) {
  clearModelAnchor();
  if (!monster || !monster.model) return;

  const built = buildThreeNode(monster.model);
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

  // Scale pedestal slightly to match creature footprint
  const footprint = Math.max(0.75, Math.hypot(size.x, size.z) * 0.65);
  pedestal.scale.set(footprint, 1, footprint);
  pedestalRing.scale.set(footprint, footprint, 1);

  const radius = Math.max(size.x, size.y, size.z, 0.8) * 0.5;
  const dist = Math.max(2.1, radius * 3.4);
  const targetY = size.y * 0.52;

  defaultTarget.set(0, targetY, 0);
  defaultCamPos.set(dist * 0.58, targetY + dist * 0.36, dist * 0.85);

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
  controls.update();
  renderer.render(scene, camera);
}
animate();

// Viewer toolbar buttons
const btnAutoRotate = document.getElementById("btn-autorotate");
const btnWireframe = document.getElementById("btn-wireframe");
const btnResetCam = document.getElementById("btn-reset-cam");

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
  const known = new Set(["undead", "beast", "humanoid", "aquatic", "destructible"]);
  return known.has(family) ? `fam-${family}` : "fam-generic";
}

function formatBiome(id) {
  return id
    .split("_")
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(" ");
}

function formatDamage(stats) {
  if (stats.damage_min === stats.damage_max) return `${stats.damage_max}`;
  return `${stats.damage_min}–${stats.damage_max}`;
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
function renderFamilyFilters() {
  const container = document.getElementById("family-filters");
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

  container.innerHTML = "";
  for (const b of buttons) {
    const el = document.createElement("button");
    el.type = "button";
    el.className = `filter-pill${activeFamily === b.id ? " active" : ""}`;
    el.textContent = b.label;
    el.addEventListener("click", () => {
      activeFamily = b.id;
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
  } else if (sortMode === "speed-desc") {
    list = [...list].sort((a, b) => b.stats.move_speed - a.stats.move_speed);
  } else if (sortMode === "name-asc") {
    list = [...list].sort((a, b) => a.name.localeCompare(b.name));
  }
  return list;
}

function renderRoster() {
  const grid = document.getElementById("monster-grid");
  const empty = document.getElementById("empty-state");
  const filtered = getFilteredMonsters();

  grid.innerHTML = "";
  empty.classList.toggle("hidden", filtered.length > 0);

  for (const m of filtered) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = `monster-card${m.id === selectedId ? " selected" : ""}`;
    card.setAttribute("role", "listitem");

    const swatches = extractPalette(m.model)
      .map((c) => `<span class="swatch" style="background:${c}"></span>`)
      .join("");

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
          <div class="card-swatches">${swatches}</div>
        </div>
        <span class="status-dot dot-${m.family}" data-tooltip="Family: ${familyLabel}" aria-label="Family: ${familyLabel}"></span>
      </div>
      <p class="card-desc">${m.description || "No field notes recorded yet."}</p>
      <div class="card-footer">
        <div class="mini-stats">
          <span>HP <strong>${m.stats.max_hp}</strong></span>
          <span>DMG <strong>${formatDamage(m.stats)}</strong></span>
          <span>SPD <strong>${m.stats.move_speed}</strong></span>
        </div>
      </div>
    `;

    card.addEventListener("click", () => selectMonster(m.id));
    grid.appendChild(card);
  }
}

function selectMonster(id) {
  const m = allMonsters.find((x) => x.id === id);
  if (!m) return;
  selectedId = id;

  // Update URL hash without scrolling
  if (window.location.hash !== `#${id}`) {
    history.replaceState(null, "", `#${id}`);
  }

  renderRoster();
  loadMonsterModel(m);

  // Header & badges
  const famBadge = document.getElementById("viewer-family-badge");
  famBadge.className = `badge ${familyClass(m.family)}`;
  famBadge.textContent = m.family;

  document.getElementById("viewer-parts-badge").textContent = `${m.part_count} 3D parts`;
  const detailNameEl = document.getElementById("detail-name");
  detailNameEl.textContent = m.name;
  detailNameEl.className = m.default_temperament === "aggressive" ? "name-aggressive" : "name-passive";
  document.getElementById("detail-id").textContent = m.id;
  document.getElementById("detail-hp").textContent = m.stats.max_hp;
  document.getElementById("detail-description").textContent =
    m.description || "No field notes recorded yet.";

  const tempEl = document.getElementById("detail-temperament");
  const isAggro = m.default_temperament === "aggressive";
  tempEl.className = `temp-pill ${isAggro ? "temp-aggressive" : "temp-passive"}`;
  tempEl.textContent = m.temperament_locked
    ? `Always ${isAggro ? "Aggressive" : "Passive"}`
    : `Default: ${isAggro ? "Aggressive" : "Passive"}`;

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
  if (m.equipment?.spell) {
    const sp = m.equipment.spell;
    equipRows.push(`
      <div class="equip-item">
        <div>
          <div class="equip-name">✨ ${sp.name}</div>
          <div class="equip-sub">Range ${sp.cast_range}u · ${sp.cooldown}s CD${sp.max_charges ? ` · ${sp.max_charges} charges` : ""}</div>
        </div>
        <span class="stat-val">${sp.min_damage === sp.max_damage ? sp.max_damage : `${sp.min_damage}–${sp.max_damage}`} DMG</span>
      </div>`);
  }
  equipList.innerHTML = equipRows.join("");
  equipSec.classList.toggle("hidden", equipRows.length === 0);

  // Traits & Biomes
  const traitsEl = document.getElementById("detail-traits");
  const chips = [];
  const biomes = m.traits?.native_biomes || [];
  if (biomes.length > 0) {
    for (const b of biomes) {
      chips.push(`<span class="trait-chip biome">🗺️ ${formatBiome(b)}</span>`);
    }
  } else {
    chips.push(`<span class="trait-chip">🗺️ Various Biomes</span>`);
  }
  chips.push(
    `<span class="trait-chip">${m.traits?.indoor_allowed ? "🏛️ Indoors & Outdoors" : "🌲 Outdoors Only"}</span>`
  );
  if (m.traits?.can_cast_magic) {
    chips.push(`<span class="trait-chip magic">✨ Spellcaster</span>`);
  }
  if (m.traits?.aquatic) {
    chips.push(`<span class="trait-chip biome">🌊 Aquatic</span>`);
  }
  traitsEl.innerHTML = chips.join("");
}

// ---------------------------------------------------------------------------
// Wire controls & boot
// ---------------------------------------------------------------------------
document.getElementById("search-input").addEventListener("input", (e) => {
  searchQuery = e.target.value;
  renderRoster();
});

document.getElementById("sort-select").addEventListener("change", (e) => {
  sortMode = e.target.value;
  renderRoster();
});

async function init() {
  try {
    const res = await fetch("./data.json", { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    allMonsters = data.monsters || [];
    statMaxes = computeStatMaxes(allMonsters);

    document.getElementById("monster-count-pill").textContent = allMonsters.length;
    document.getElementById("generated-at").textContent = data.generated_at
      ? new Date(data.generated_at).toLocaleString()
      : "—";

    renderFamilyFilters();
    renderRoster();

    const hashId = window.location.hash.replace(/^#/, "");
    const initial = allMonsters.find((m) => m.id === hashId) || allMonsters[0];
    if (initial) {
      selectMonster(initial.id);
    }
  } catch (err) {
    console.error("Failed to load data.json:", err);
    document.getElementById("detail-name").textContent = "Could not load data.json";
    document.getElementById("detail-description").textContent =
      "If you opened index.html directly via file://, run a local server instead:\n\npython -m http.server -d wiki 8000\n\nThen open http://localhost:8000";
  }
}

init();
