"""THROWAWAY SPIKE - put the Blender .glb files into one HTML page (embedded, works from file://).
Usage: python3 glb_viewer.py out/scene/tua-industrial.glb out/scene/tua-desert.glb -> out/scene/viewer.html"""
import base64, json, subprocess, sys
from pathlib import Path
files = [Path(p) for p in sys.argv[1:]]
data = {f.stem.split("-")[-1]: base64.b64encode(f.read_bytes()).decode() for f in files}
html = r"""<!doctype html><html><head><meta charset="utf-8"><title>Blender scene test</title>
<style>body{margin:0;overflow:hidden;font:14px system-ui;background:#222}#ui{position:fixed;top:10px;left:10px;color:#fff;background:#0009;padding:8px 12px;border-radius:8px}
button{margin-right:6px;padding:4px 10px;border-radius:6px;border:0;cursor:pointer}</style>
<script type="importmap">{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js","three/addons/":"https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/"}}</script></head>
<body><div id="ui">Theme: <span id="themes"></span> | <button id="walk">Walk (WASD, mouse, Esc)</button><span id="info"></span></div>
<script type="module">
import * as THREE from "three";
import {GLTFLoader} from "three/addons/loaders/GLTFLoader.js";
import {OrbitControls} from "three/addons/controls/OrbitControls.js";
import {PointerLockControls} from "three/addons/controls/PointerLockControls.js";
const DATA = __DATA__;
const r = new THREE.WebGLRenderer({antialias:true}); r.setSize(innerWidth, innerHeight); r.setPixelRatio(devicePixelRatio);
r.shadowMap.enabled = true; r.toneMapping = THREE.ACESFilmicToneMapping; document.body.appendChild(r.domElement);
const scene = new THREE.Scene(); const cam = new THREE.PerspectiveCamera(60, innerWidth/innerHeight, 0.1, 1000);
scene.add(new THREE.HemisphereLight(0xffffff, 0x666655, 1.2));
const sun = new THREE.DirectionalLight(0xffffff, 2.2); sun.position.set(-40, 60, 30); sun.castShadow = true;
sun.shadow.mapSize.set(4096, 4096); sun.shadow.bias = -0.0004; sun.shadow.normalBias = 0.06; Object.assign(sun.shadow.camera, {left:-70,right:70,top:70,bottom:-70,far:250}); scene.add(sun);
const orbit = new OrbitControls(cam, r.domElement); const fp = new PointerLockControls(cam, document.body);
let model = null, center = new THREE.Vector3();
function load(name){
  const bin = Uint8Array.from(atob(DATA[name]), c => c.charCodeAt(0));
  new GLTFLoader().parse(bin.buffer, "", g => {
    if (model) scene.remove(model); model = g.scene;
    model.traverse(o => { if (o.isMesh){ o.castShadow = o.receiveShadow = true; } });
    scene.add(model); const box = new THREE.Box3().setFromObject(model); box.getCenter(center);
    sun.target.position.copy(center); scene.add(sun.target); sun.position.copy(center).add(new THREE.Vector3(-40,60,30));
    scene.background = new THREE.Color(name === "desert" ? 0xd9c3a0 : 0x8b96a3);
    if (!fp.isLocked){ cam.position.copy(center).add(new THREE.Vector3(-5, 45, 50)); orbit.target.copy(center); orbit.update(); }
  });
}
const t = document.getElementById("themes");
for (const n of Object.keys(DATA)){ const b = document.createElement("button"); b.textContent = n; b.onclick = () => load(n); t.appendChild(b); }
load(Object.keys(DATA)[0]);
document.getElementById("walk").onclick = () => { cam.position.set(center.x - 20, 1.7, center.z); fp.lock(); };
fp.addEventListener("lock", () => orbit.enabled = false); fp.addEventListener("unlock", () => orbit.enabled = true);
const keys = {}; onkeydown = e => keys[e.code] = true; onkeyup = e => keys[e.code] = false;
const clock = new THREE.Clock();
(function loop(){ const dt = clock.getDelta();
  if (fp.isLocked){ const s = 6*dt; if(keys.KeyW) fp.moveForward(s); if(keys.KeyS) fp.moveForward(-s); if(keys.KeyD) fp.moveRight(s); if(keys.KeyA) fp.moveRight(-s); cam.position.y = 1.7; }
  r.render(scene, cam); requestAnimationFrame(loop); })();
onresize = () => { cam.aspect = innerWidth/innerHeight; cam.updateProjectionMatrix(); r.setSize(innerWidth, innerHeight); };
</script></body></html>"""
out = files[0].parent / "viewer.html"
out.write_text(html.replace("__DATA__", json.dumps(data)))
print(out, f"{out.stat().st_size/1e6:.1f} MB")
