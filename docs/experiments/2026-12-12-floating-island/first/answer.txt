

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x87b7d8);
  scene.fog = new THREE.Fog(0x87b7d8, 60, 160);

  const camera = new THREE.PerspectiveCamera(45, 1024 / 768, 0.1, 300);
  camera.position.set(18, 12, 26);
  camera.lookAt(0, 4, 0);

  const hemi = new THREE.HemisphereLight(0xcfe8ff, 0x5a6b4a, 1.1);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xfff2c8, 1.6);
  sun.position.set(-18, 28, 12);
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0x9fc4ff, 0.45);
  fill.position.set(20, 8, -18);
  scene.add(fill);

  const wood = new THREE.MeshStandardMaterial({ color: 0x8a5a2b, roughness: 0.85, metalness: 0.05 });
  const woodDark = new THREE.MeshStandardMaterial({ color: 0x5f3a1d, roughness: 0.9 });
  const stone = new THREE.MeshStandardMaterial({ color: 0x8d8d84, roughness: 0.95 });
  const leaf = new THREE.MeshStandardMaterial({ color: 0x2f6b3a, roughness: 0.9 });
  const leaf2 = new THREE.MeshStandardMaterial({ color: 0x3f7d45, roughness: 0.9 });
  const water = new THREE.MeshStandardMaterial({ color: 0x2f7fa8, roughness: 0.25, metalness: 0.15, transparent: true, opacity: 0.82 });
  const foam = new THREE.MeshStandardMaterial({ color: 0xe8f6ff, roughness: 0.6, transparent: true, opacity: 0.75 });

  const island = new THREE.Mesh(new THREE.CylinderGeometry(11, 7, 5, 24), stone);
  island.position.y = -2.5;
  scene.add(island);
  const grass = new THREE.Mesh(new THREE.CylinderGeometry(10.6, 10.6, 0.7, 24), new THREE.MeshStandardMaterial({ color: 0x4f8a3d, roughness: 0.95 }));
  grass.position.y = 0.35;
  scene.add(grass);

  const cabin = new THREE.Group();
  const cabinBase = new THREE.Mesh(new THREE.BoxGeometry(4.2, 2.4, 3.2), wood);
  cabinBase.position.y = 1.2;
  cabin.add(cabinBase);
  const roof = new THREE.Mesh(new THREE.ConeGeometry(3.4, 2.2, 4), woodDark);
  roof.position.y = 3.35;
  roof.rotation.y = Math.PI / 4;
  cabin.add(roof);
  const door = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.6, 0.18), woodDark);
  door.position.set(0, 0.9, 1.62);
  cabin.add(door);
  const window = new THREE.Mesh(new THREE.BoxGeometry(1.2, 0.9, 0.12), new THREE.MeshStandardMaterial({ color: 0xffd98a, emissive: 0xffb84d, emissiveIntensity: 0.55 }));
  window.position.set(1.35, 1.35, 1.62);
  cabin.add(window);
  cabin.position.set(-2.2, 0.7, -1.2);
  scene.add(cabin);

  function pine(x, z, s) {
    const g = new THREE.Group();
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.3, 1.1, 8), woodDark);
    trunk.position.y = 0.55;
    g.add(trunk);
    for (let i = 0; i < 3; i++) {
      const cone = new THREE.Mesh(new THREE.ConeGeometry(1.15 - i * 0.28, 1.35, 8), i % 2 ? leaf2 : leaf);
      cone.position.y = 1.35 + i * 0.72;
      g.add(cone);
    }
    g.position.set(x, 0.7, z);
    g.scale.setScalar(s);
    scene.add(g);
  }
  pine(4.8, -3.2, 1.15);
  pine(6.2, -1.2, 0.95);
  pine(3.6, 2.4, 1.05);
  pine(-5.4, 2.8, 0.9);
  pine(-6.4, -2.6, 1.1);
  pine(1.8, -5.2, 0.85);

  const lake = new THREE.Mesh(new THREE.CylinderGeometry(4.2, 4.2, 0.35, 28), water);
  lake.position.set(5.2, -0.15, 4.6);
  scene.add(lake);
  const foamRing = new THREE.Mesh(new THREE.TorusGeometry(4.15, 0.18, 8, 28), foam);
  foamRing.rotation.x = Math.PI / 2;
  foamRing.position.set(5.2, 0.05, 4.6);
  scene.add(foamRing);

  const bridge = new THREE.Group();
  const deck = new THREE.Mesh(new THREE.BoxGeometry(6.4, 0.35, 1.35), wood);
  deck.position.set(0, 0, 0);
  bridge.add(deck);
  for (let i = -2; i <= 2; i++) {
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.12, 1.0, 8), woodDark);
    post.position.set(i * 1.25, 0.55, 0.55);
    bridge.add(post);
    const post2 = post.clone();
    post2.position.z = -0.55;
    bridge.add(post2);
  }
  bridge.position.set(-1.2, 1.15, 5.2);
  bridge.rotation.y = -0.18;
  scene.add(bridge);

  const waterfall = new THREE.Group();
  const cliff = new THREE.Mesh(new THREE.BoxGeometry(3.2, 4.2, 2.2), stone);
  cliff.position.set(-7.2, 1.2, -5.4);
  waterfall.add(cliff);
  const falls = new THREE.Mesh(new THREE.PlaneGeometry(1.7, 4.4), new THREE.MeshStandardMaterial({ color: 0xdff6ff, roughness: 0.35, transparent: true, opacity: 0.78 }));
  falls.position.set(-7.2, 1.0, -4.25);
  waterfall.add(falls);
  const pool = new THREE.Mesh(new THREE.CylinderGeometry(1.7, 1.7, 0.28, 20), water);
  pool.position.set(-7.2, -1.35, -3.7);
  waterfall.add(pool);
  scene.add(waterfall);

  const path = new THREE.Mesh(new THREE.CylinderGeometry(1.15, 1.15, 0.18, 18), new THREE.MeshStandardMaterial({ color: 0x9a7a4d, roughness: 0.95 }));
  path.position.set(-1.2, 0.78, 2.2);
  path.scale.set(1.6, 1, 0.55);
  scene.add(path);

  const clouds = new THREE.Group();
  for (let i = 0; i < 4; i++) {
    const cloud = new THREE.Mesh(new THREE.SphereGeometry(1.1, 12, 8), new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 1 }));
    cloud.scale.set(1.6, 0.55, 1.0);
    cloud.position.set(-14 + i * 9, 13 + (i % 2) * 1.4, -10 + (i % 3) * 6);
    clouds.add(cloud);
  }
  scene.add(clouds);

  return { scene, camera };
}