

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x87b5d6);
  scene.fog = new THREE.Fog(0x87b5d6, 60, 160);

  const camera = new THREE.PerspectiveCamera(42, 1024 / 768, 0.1, 300);
  camera.position.set(0, 18, 46);
  camera.lookAt(0, 4, 0);

  const hemi = new THREE.HemisphereLight(0xcfe8ff, 0x5a7a4a, 1.0);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xfff2d0, 1.6);
  sun.position.set(-18, 30, 14);
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0xbfd8ff, 0.45);
  fill.position.set(20, 10, -18);
  scene.add(fill);

  const wood = new THREE.MeshStandardMaterial({ color: 0x8a5a2b, roughness: 0.85, metalness: 0.05 });
  const woodDark = new THREE.MeshStandardMaterial({ color: 0x5f3a1d, roughness: 0.9 });
  const bark = new THREE.MeshStandardMaterial({ color: 0x4a2f1a, roughness: 0.95 });
  const pine = new THREE.MeshStandardMaterial({ color: 0x1f6b3a, roughness: 0.9 });
  const pineDark = new THREE.MeshStandardMaterial({ color: 0x155231, roughness: 0.9 });
  const rock = new THREE.MeshStandardMaterial({ color: 0x6f6a63, roughness: 0.95 });
  const grass = new THREE.MeshStandardMaterial({ color: 0x4f8a3a, roughness: 0.9 });
  const water = new THREE.MeshStandardMaterial({ color: 0x2f7fa8, roughness: 0.25, metalness: 0.15, transparent: true, opacity: 0.82 });
  const foam = new THREE.MeshStandardMaterial({ color: 0xe8f4f8, roughness: 0.6, transparent: true, opacity: 0.9 });
  const snow = new THREE.MeshStandardMaterial({ color: 0xf2f6f8, roughness: 0.7 });

  // Floating island: top disc + tapered underside
  const island = new THREE.Group();
  const top = new THREE.Mesh(new THREE.CylinderGeometry(11, 9.5, 2.2, 48), grass);
  top.position.y = 0;
  island.add(top);
  const under = new THREE.Mesh(new THREE.ConeGeometry(9.5, 9, 48), rock);
  under.position.y = -5.6;
  under.rotation.x = Math.PI;
  island.add(under);
  const tip = new THREE.Mesh(new THREE.ConeGeometry(2.2, 4.5, 24), rock);
  tip.position.y = -11.5;
  tip.rotation.x = Math.PI;
  island.add(tip);
  scene.add(island);

  // Cabin
  const cabin = new THREE.Group();
  const cabinBase = new THREE.Mesh(new THREE.BoxGeometry(4.2, 2.6, 3.4), wood);
  cabinBase.position.set(-3.2, 1.3, -1.2);
  cabin.add(cabinBase);
  const roof = new THREE.Mesh(new THREE.ConeGeometry(3.4, 2.2, 4), woodDark);
  roof.position.set(-3.2, 3.7, -1.2);
  roof.rotation.y = Math.PI / 4;
  cabin.add(roof);
  const chimney = new THREE.Mesh(new THREE.BoxGeometry(0.7, 1.6, 0.7), rock);
  chimney.position.set(-1.6, 4.0, -1.2);
  cabin.add(chimney);
  const door = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.7, 0.18), woodDark);
  door.position.set(-3.2, 1.0, 0.55);
  cabin.add(door);
  const window = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.9, 0.16), new THREE.MeshStandardMaterial({ color: 0xffd76a, emissive: 0xffb84a, emissiveIntensity: 0.7 }));
  window.position.set(-1.7, 1.6, -1.2);
  window.rotation.y = Math.PI / 2;
  cabin.add(window);
  scene.add(cabin);

  // Pine forest (fixed coordinates)
  const pines = [
    [4.5, -3.5, 1.0], [6.2, -1.2, 0.8], [5.0, 2.2, 0.9], [7.0, 3.4, 0.7],
    [-6.5, 2.8, 0.85], [-7.2, 0.6, 0.75], [-5.6, -3.8, 0.9], [2.2, -4.6, 0.8]
  ];
  pines.forEach(([x, z, s], i) => {
    const tree = new THREE.Group();
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.28 * s, 0.36 * s, 1.4 * s, 8), bark);
    trunk.position.y = 0.7 * s;
    tree.add(trunk);
    const layers = 3;
    for (let l = 0; l < layers; l++) {
      const r = (1.5 - l * 0.42) * s;
      const h = 1.5 * s;
      const cone = new THREE.Mesh(new THREE.ConeGeometry(r, h, 10), l % 2 === 0 ? pine : pineDark);
      cone.position.y = (1.4 + l * 0.95) * s;
      tree.add(cone);
    }
    tree.position.set(x, 1.1, z);
    tree.scale.setScalar(s);
    scene.add(tree);
  });

  // Waterfall: cliff + falling water + foam
  const cliff = new THREE.Mesh(new THREE.BoxGeometry(3.2, 5.2, 2.4), rock);
  cliff.position.set(8.2, 2.4, -4.6);
  scene.add(cliff);
  const waterfall = new THREE.Mesh(new THREE.BoxGeometry(1.5, 4.6, 0.55), new THREE.MeshStandardMaterial({ color: 0x9fd8e8, roughness: 0.35, transparent: true, opacity: 0.88 }));
  waterfall.position.set(8.2, 1.6, -3.35);
  scene.add(waterfall);
  const foamPool = new THREE.Mesh(new THREE.CylinderGeometry(1.7, 1.7, 0.35, 24), foam);
  foamPool.position.set(8.2, -0.35, -3.0);
  scene.add(foamPool);

  // Small lake
  const lake = new THREE.Mesh(new THREE.CylinderGeometry(3.4, 3.4, 0.45, 32), water);
  lake.position.set(-1.5, -0.55, 5.6);
  scene.add(lake);
  const lakeRim = new THREE.Mesh(new THREE.TorusGeometry(3.4, 0.28, 8, 32), grass);
  lakeRim.position.set(-1.5, -0.35, 5.6);
  lakeRim.rotation.x = Math.PI / 2;
  scene.add(lakeRim);

  // Wooden bridge over lake
  const bridge = new THREE.Group();
  const deck = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.35, 1.5), wood);
  deck.position.set(-1.5, 0.55, 5.6);
  bridge.add(deck);
  for (let i = 0; i < 5; i++) {
    const plank = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.12, 1.5), woodDark);
    plank.position.set(-4.2 + i * 1.15, 0.78, 5.6);
    bridge.add(plank);
  }
  const railL = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.22, 0.18), woodDark);
  railL.position.set(-1.5, 1.05, 4.95);
  bridge.add(railL);
  const railR = railL.clone();
  railR.position.z = 6.25;
  bridge.add(railR);
  for (let i = 0; i < 4; i++) {
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.12, 0.9, 8), bark);
    post.position.set(-4.0 + i * 1.55, 0.95, 4.95);
    bridge.add(post);
    const post2 = post.clone();
    post2.position.z = 6.25;
    bridge.add(post2);
  }
  scene.add(bridge);

  // Rocks and small stones
  const rocks = [
    [-7.5, -2.2, 0.9], [3.8, 4.8, 0.7], [6.8, 1.8, 0.8], [-4.8, 4.2, 0.6]
  ];
  rocks.forEach(([x, z, s]) => {
    const r = new THREE.Mesh(new THREE.DodecahedronGeometry(s, 0), rock);
    r.position.set(x, 1.0, z);
    r.scale.set(1, 0.75, 1);
    scene.add(r);
  });

  // Snow cap on cliff top
  const cap = new THREE.Mesh(new THREE.BoxGeometry(3.3, 0.35, 2.5), snow);
  cap.position.set(8.2, 5.0, -4.6);
  scene.add(cap);

  // Underside hanging rocks
  for (let i = 0; i < 5; i++) {
    const a = (i / 5) * Math.PI * 2;
    const r = new THREE.Mesh(new THREE.DodecahedronGeometry(0.55 + i * 0.08, 0), rock);
    r.position.set(Math.cos(a) * 5.5, -7.5 - i * 0.7, Math.sin(a) * 5.5);
    scene.add(r);
  }

  return { scene, camera };
}
