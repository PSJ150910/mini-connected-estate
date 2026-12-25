// The 3D viewer: reads the IFC model in the browser, draws it, and tells Python what was clicked.
//
//   Python  --- args (IFC text, colours, labels, selected) -->  this file
//   Python  <-- {id, kind, n} when a room or asset is clicked --  this file
//
// web-ifc (That Open Engine) turns IFC text into triangles. three.js draws the triangles.
// If you change this file:  cd dashboard/viewer/source && npm install && npm run build

import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { IfcAPI } from "web-ifc";

const ASSET_COLOUR = "#5b6b7b";
const ROOM_OPACITY = 0.45; // see-through, so you can see the equipment inside
const canvasBox = document.getElementById("canvas");
const floorBar = document.getElementById("floors");
const tip = document.getElementById("tip");
const message = document.getElementById("message");

// ---------------------------------------------------------------
// 1. TALKING TO STREAMLIT (small messages between the iframe and the page)
// ---------------------------------------------------------------
const send = (type, data = {}) =>
  window.parent.postMessage({ isStreamlitMessage: true, type, ...data }, "*");
const tellPython = (value) => send("streamlit:setComponentValue", { value, dataType: "json" });

// ---------------------------------------------------------------
// 2. THE 3D SCENE: camera, lights, mouse control
// ---------------------------------------------------------------
const scene = new THREE.Scene();
scene.background = new THREE.Color("#f4f6f8");
const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 2000);
const renderer = new THREE.WebGLRenderer({ antialias: true });
renderer.setPixelRatio(window.devicePixelRatio);
canvasBox.appendChild(renderer.domElement);
scene.add(new THREE.HemisphereLight("#ffffff", "#b8c0c8", 2.2));
const sun = new THREE.DirectionalLight("#ffffff", 1.6);
sun.position.set(30, 60, 40);
scene.add(sun);
const controls = new OrbitControls(camera, renderer.domElement);
controls.maxPolarAngle = Math.PI / 2.05; // do not go under the ground

let drawQueued = false;
function draw() {
  if (drawQueued) return; // draw only when something changed: saves the laptop battery
  drawQueued = true;
  requestAnimationFrame(() => {
    drawQueued = false;
    renderer.render(scene, camera);
  });
}
controls.addEventListener("change", draw);

// ---------------------------------------------------------------
// 3. READING THE IFC MODEL
// ---------------------------------------------------------------
let items = []; // every drawn thing: {id, kind, building, floor, mesh, edges, box, label}
let args = {};
let floor = "All floors";
let loadedText = null;
let ifcApi = null;
let ifcReady = null; // a promise: "the IFC reader will be ready"

// On a slow connection Python sends new arguments while the reader is still downloading.
// Everybody waits for the same download, so nobody uses a reader that is not ready.
function openReader() {
  ifcReady ??= (async () => {
    const api = new IfcAPI();
    api.SetWasmPath(new URL("./", window.location.href).href, true);
    await api.Init();
    ifcApi = api;
  })().catch((error) => {
    ifcReady = null; // the download failed: try again next time
    throw error;
  });
  return ifcReady;
}

async function readModel(text) {
  await openReader();
  const model = ifcApi.OpenModel(new TextEncoder().encode(text));
  const found = [];
  // Walk down the family tree: project > site > building > storey > room > equipment
  const walk = (node, place) => {
    const here = { ...place };
    const type = node.type.toUpperCase();
    if (type === "IFCBUILDING") here.building = node.Description?.value;
    if (type === "IFCBUILDINGSTOREY") here.floor = node.Name?.value;
    if (node.Representation) {
      const kind = type === "IFCSPACE" ? "room" : type === "IFCSLAB" ? "slab" : "asset";
      found.push({ id: node.Name?.value, kind, ...here, geometry: geometryOf(model, node.expressID) });
    }
    for (const child of node.children ?? []) walk(child, here);
  };
  walk(await ifcApi.properties.getSpatialStructure(model, true), {});
  ifcApi.CloseModel(model);
  return found;
}

function geometryOf(model, expressID) {
  const flat = ifcApi.GetFlatMesh(model, expressID);
  const positions = [];
  const point = new THREE.Vector3();
  for (let g = 0; g < flat.geometries.size(); g++) {
    const part = flat.geometries.get(g);
    const raw = ifcApi.GetGeometry(model, part.geometryExpressID);
    const vertices = ifcApi.GetVertexArray(raw.GetVertexData(), raw.GetVertexDataSize()); // x y z + normal
    const indices = ifcApi.GetIndexArray(raw.GetIndexData(), raw.GetIndexDataSize());
    const matrix = new THREE.Matrix4().fromArray(part.flatTransformation);
    for (const i of indices) {
      point.fromArray(vertices, i * 6).applyMatrix4(matrix); // each vertex = 6 numbers
      positions.push(point.x, point.y, point.z);
    }
    raw.delete();
  }
  const geometry = new THREE.BufferGeometry();
  geometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geometry.computeVertexNormals();
  return geometry;
}

// ---------------------------------------------------------------
// 4. DRAWING
// ---------------------------------------------------------------
function makeLabel(text) {
  const canvas = document.createElement("canvas");
  canvas.width = 512;
  canvas.height = 176;
  const pen = canvas.getContext("2d");
  pen.fillStyle = "rgba(255,255,255,0.94)";
  pen.beginPath();
  pen.roundRect(4, 4, 504, 168, 28);
  pen.fill();
  pen.fillStyle = "#191919";
  pen.textAlign = "center";
  const [name, value] = text.split("\n");
  if (!name) {
    pen.font = "bold 120px system-ui, sans-serif"; // only a number: write it big
    pen.fillText(value, 256, 130, 480);
  }
  pen.font = "52px system-ui, sans-serif";
  pen.fillText(name, 256, value ? 68 : 106, 480);
  if (name && value) {
    pen.font = "bold 66px system-ui, sans-serif";
    pen.fillText(value, 256, 142, 480);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map: texture, depthTest: false }));
  sprite.scale.set(5.4, 1.86, 1);
  sprite.renderOrder = 10;
  return sprite;
}

// The real buildings stand in one long line, which looks tiny on a screen. So we draw them in
// rows, closer together. Only the drawing moves: the IFC model itself is never changed.
function closerTogether(found) {
  const boxes = {};
  for (const f of found) {
    f.geometry.computeBoundingBox();
    (boxes[f.building] ??= new THREE.Box3()).union(f.geometry.boundingBox);
  }
  const names = Object.keys(boxes).sort((a, b) => boxes[a].min.x - boxes[b].min.x);
  const width = (name) => boxes[name].max.x - boxes[name].min.x;
  const longestRow = Math.max(...names.map(width)) * 1.6;
  const gap = 5;
  const rows = [[]];
  let used = 0;
  for (const name of names) {
    if (used && used + gap + width(name) > longestRow) {
      rows.push([]);
      used = 0;
    }
    rows.at(-1).push(name);
    used += (used ? gap : 0) + width(name);
  }
  const moves = {};
  let front = 0;
  for (const row of rows) {
    let x = -(row.reduce((sum, name) => sum + width(name), 0) + gap * (row.length - 1)) / 2; // centred
    const depth = Math.max(...row.map((name) => boxes[name].max.z - boxes[name].min.z));
    for (const name of row) {
      moves[name] = { x: x - boxes[name].min.x, z: front - boxes[name].min.z };
      x += width(name) + gap;
    }
    front += depth + gap;
  }
  return moves;
}

function buildScene(found) {
  for (const item of items) {
    scene.remove(item.mesh, item.edges);
    if (item.label) scene.remove(item.label);
  }
  const moves = closerTogether(found);
  items = found.map((f) => {
    f.geometry.translate(moves[f.building].x, 0, moves[f.building].z);
    const isRoom = f.kind === "room";
    const material = new THREE.MeshLambertMaterial({
      color: f.kind === "slab" ? "#d5dae0" : ASSET_COLOUR,
      transparent: isRoom,
      opacity: isRoom ? ROOM_OPACITY : 1,
      depthWrite: !isRoom,
    });
    const mesh = new THREE.Mesh(f.geometry, material);
    const edges = new THREE.LineSegments(
      new THREE.EdgesGeometry(f.geometry),
      new THREE.LineBasicMaterial({ color: "#7d8894" }),
    );
    scene.add(mesh, edges);
    return { ...f, mesh, edges, box: new THREE.Box3().setFromObject(mesh), label: null, labelText: null };
  });
  const floors = [...new Set(items.map((i) => i.floor))].sort((a, b) => a.startsWith("Ground") ? -1 : b.startsWith("Ground") ? 1 : a.localeCompare(b));
  floorBar.replaceChildren();
  for (const name of ["All floors", ...floors]) {
    const button = document.createElement("button");
    button.textContent = name;
    button.onclick = () => {
      floor = name;
      paint();
    };
    floorBar.appendChild(button);
  }
}

const isVisible = (item) =>
  (floor === "All floors" || item.floor === floor) && (!args.building || item.building === args.building);

function paint() {
  for (const item of items) {
    const visible = isVisible(item);
    const style = args.styles?.[item.id] ?? {};
    const selected = item.id === args.selected;
    item.mesh.visible = item.edges.visible = visible;
    if (item.kind !== "slab") item.mesh.material.color.set(style.color ?? ASSET_COLOUR);
    if (item.kind === "room") item.mesh.material.opacity = selected ? 0.8 : style.faint ? 0.12 : ROOM_OPACITY;
    item.edges.material.color.set(selected ? "#111111" : "#7d8894");
    if (style.label !== item.labelText) {
      if (item.label) scene.remove(item.label);
      item.label = style.label ? makeLabel(style.label) : null;
      item.labelText = style.label;
      if (item.label) {
        item.box.getCenter(item.label.position);
        item.label.position.y = item.box.max.y - 1; // near the top of the room's front wall
        item.label.position.z = item.box.max.z;
        scene.add(item.label);
      }
    }
    if (item.label) item.label.visible = visible;
  }
  for (const button of floorBar.children) button.classList.toggle("on", button.textContent === floor);
  draw();
}

function frameCamera() {
  const box = new THREE.Box3();
  for (const item of items) if (!args.building || item.building === args.building) box.union(item.box);
  if (box.isEmpty()) return;
  const centre = box.getCenter(new THREE.Vector3());
  const direction = new THREE.Vector3(0, 0.62, 0.78).normalize(); // from the front, a bit above
  const corners = [0, 1, 2, 3, 4, 5, 6, 7].map(
    (i) => new THREE.Vector3(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z),
  );
  // Step back until all 8 corners fit in the picture
  for (let distance = 5; distance < 1000; distance *= 1.03) {
    camera.position.copy(centre).addScaledVector(direction, distance);
    camera.lookAt(centre);
    camera.updateMatrixWorld();
    const fits = corners.every((corner) => {
      const p = corner.clone().project(camera);
      return p.z < 1 && Math.abs(p.x) < 0.95 && Math.abs(p.y) < 0.8;
    });
    if (fits) break;
  }
  controls.target.copy(centre);
  controls.update();
}

function resize() {
  const width = canvasBox.clientWidth;
  const height = canvasBox.clientHeight;
  if (!width || !height) return;
  camera.aspect = width / height;
  camera.updateProjectionMatrix();
  renderer.setSize(width, height);
  draw();
}

// ---------------------------------------------------------------
// 5. CLICKING: shoot a straight line ("ray") from the mouse into the scene
// ---------------------------------------------------------------
const ray = new THREE.Raycaster();
function itemUnder(event) {
  const area = renderer.domElement.getBoundingClientRect();
  const mouse = new THREE.Vector2(
    ((event.clientX - area.left) / area.width) * 2 - 1,
    -((event.clientY - area.top) / area.height) * 2 + 1,
  );
  ray.setFromCamera(mouse, camera);
  const targets = items.filter((i) => isVisible(i) && i.kind !== "slab");
  const hits = ray.intersectObjects(targets.map((i) => i.mesh), false);
  const hitItems = hits.map((h) => ({ item: targets.find((t) => t.mesh === h.object), point: h.point }));
  if (!hitItems.length) return null;
  const first = hitItems[0].item;
  if (first.kind === "asset") return first;
  // Rooms are see-through: equipment standing INSIDE the room you point at wins over the room
  const inside = hitItems.find((h) => h.item.kind === "asset" && first.box.containsPoint(h.point));
  return inside ? inside.item : first;
}

let pressed = null;
renderer.domElement.addEventListener("pointerdown", (e) => (pressed = [e.clientX, e.clientY]));
renderer.domElement.addEventListener("pointerup", (e) => {
  if (!pressed || Math.hypot(e.clientX - pressed[0], e.clientY - pressed[1]) > 5) return; // a drag, not a click
  const item = itemUnder(e);
  if (!item) return;
  args.selected = item.id;
  paint();
  tellPython({ id: item.id, kind: item.kind, n: Date.now() }); // n makes every click different
});
renderer.domElement.addEventListener("pointermove", (e) => {
  const item = e.buttons ? null : itemUnder(e);
  renderer.domElement.style.cursor = item ? "pointer" : "grab";
  tip.style.display = item ? "block" : "none";
  if (!item) return;
  tip.textContent = args.styles?.[item.id]?.tip ?? item.id;
  tip.style.left = `${Math.min(e.clientX + 14, canvasBox.clientWidth - tip.offsetWidth - 4)}px`;
  tip.style.top = `${e.clientY + 14}px`;
});
renderer.domElement.addEventListener("pointerleave", () => (tip.style.display = "none"));

// ---------------------------------------------------------------
// 6. EVERY TIME PYTHON SENDS NEW ARGUMENTS
// ---------------------------------------------------------------
let latestRender = 0;
async function onRender(newArgs) {
  const turn = ++latestRender;
  const buildingChanged = newArgs.building !== args.building;
  args = newArgs;
  canvasBox.style.height = `${args.height}px`;
  send("streamlit:setFrameHeight", { height: args.height });
  resize();
  if (args.ifc_text !== loadedText) {
    const text = args.ifc_text;
    message.textContent = "Reading the building model...";
    try {
      const found = await readModel(text);
      if (turn !== latestRender && args.ifc_text !== text) return; // a newer model arrived meanwhile
      buildScene(found);
      loadedText = text;
      message.textContent = "";
    } catch (error) {
      console.error(error);
      message.textContent = `Could not read this IFC model: ${error.message ?? error}`;
      return;
    }
    frameCamera();
  } else if (buildingChanged) {
    floor = "All floors";
    frameCamera();
  }
  paint();
}

window.addEventListener("message", (event) => {
  if (event.data?.type === "streamlit:render") onRender(event.data.args);
});
new ResizeObserver(() => {
  resize();
}).observe(canvasBox);
send("streamlit:componentReady", { apiVersion: 1 });
