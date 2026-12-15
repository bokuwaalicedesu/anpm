

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x87b5d6);
  scene.fog = new THREE.Fog(0x87b5d6, 60, 160);

  const camera = new THREE.PerspectiveCamera(45, 1024 / 768, 0.1, 300);
  camera.position.set(22.5, 15, 32.5);
  camera.lookAt(0, -3.25, 0);

  const hemi = new THREE.HemisphereLight(0xcfe8ff, 0x5a7a4a, 1.0);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xfff2d0, 1.6);
  sun.position.set(-14, 22, 10);
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0xbfd8ff, 0.45);
  fill.position.set(12, 8, -14);
  scene.add(fill);

  const wood = new THREE.MeshStandardMaterial({ color: 0x8a5a2b, roughness: 0.85, metalness: 0.05 });
  const woodDark = new THREE.MeshStandardMaterial({ color: 0x5f3a1d, roughness: 0.9 });
  const bark = new THREE.MeshStandardMaterial({ color: 0x4a2f1a, roughness: 0.95 });
  const leaf = new THREE.MeshStandardMaterial({ color: 0x2f6b3a, roughness: 0.9 });
  const leaf2 = new THREE.MeshStandardMaterial({ color: 0x3f7d45, roughness: 0.9 });
  const stone = new THREE.MeshStandardMaterial({ color: 0x8b8b83, roughness: 0.95 });
  const water = new THREE.MeshStandardMaterial({ color: 0x2f7fa8, roughness: 0.25, metalness: 0.15, transparent: true, opacity: 0.82 });
  const foam = new THREE.MeshStandardMaterial({ color: 0xe8f4f8, roughness: 0.6, transparent: true, opacity: 0.85 });

  // Floating island: irregular rock underside + grass top
  const island = new THREE.Group();
  const rockGeo = new THREE.ConeGeometry(9, 12, 9, 3);
  const rock = new THREE.Mesh(rockGeo, stone);
  rock.position.y = -6.5;
  rock.rotation.y = 0.4;
  rock.rotation.x = 3.14159;
  island.add(rock);
  const grass = new THREE.Mesh(new THREE.CylinderGeometry(8.6, 8.2, 1.6, 24), new THREE.MeshStandardMaterial({ color: 0x4f8a3a, roughness: 0.9 }));
  grass.position.y = 0.2;
  island.add(grass);
  const rim = new THREE.Mesh(new THREE.TorusGeometry(8.35, 0.55, 8, 28), new THREE.MeshStandardMaterial({ color: 0x3f6f2e, roughness: 0.95 }));
  rim.rotation.x = Math.PI / 2;
  rim.position.y = 0.95;
  island.add(rim);
  scene.add(island);

  // Small lake (front-left)
  const lake = new THREE.Mesh(new THREE.CylinderGeometry(3.1, 3.1, 0.35, 24), water);
  lake.position.set(-4.6, 1.05, 4.2);
  scene.add(lake);
  const lakeRim = new THREE.Mesh(new THREE.TorusGeometry(3.05, 0.28, 8, 24), new THREE.MeshStandardMaterial({ color: 0x6b4a2a, roughness: 0.9 }));
  lakeRim.rotation.x = Math.PI / 2;
  lakeRim.position.set(-4.6, 1.18, 4.2);
  scene.add(lakeRim);

  // Waterfall (back-right): cliff, stream, foam
  const cliff = new THREE.Mesh(new THREE.BoxGeometry(4.2, 5.2, 3.2), stone);
  cliff.position.set(5.4, 2.6, -4.6);
  cliff.rotation.y = -0.25;
  scene.add(cliff);
  const stream = new THREE.Mesh(new THREE.BoxGeometry(1.5, 4.6, 0.9), new THREE.MeshStandardMaterial({color: 0x1e90ff}));
  stream.position.set(5.4, 2.0, -2.55);
  stream.rotation.x = 0.12;
  scene.add(stream);
  const pool = new THREE.Mesh(new THREE.CylinderGeometry(1.7, 1.7, 0.3, 20), water);
  pool.position.set(5.4, 0.95, -1.35);
  scene.add(pool);
  const poolFoam = new THREE.Mesh(new THREE.CylinderGeometry(1.15, 1.15, 0.12, 20), foam);
  poolFoam.position.set(5.4, 1.18, -1.35);
  scene.add(poolFoam);

  // Wooden cabin (center-left)
  const cabin = new THREE.Group();
  const cabinBase = new THREE.Mesh(new THREE.BoxGeometry(3.4, 2.2, 2.6), wood);
  cabinBase.position.y = 1.1;
  cabin.add(cabinBase);
  const cabinRoof = new THREE.Mesh(new THREE.ConeGeometry(2.55, 1.7, 4), woodDark);
  cabinRoof.position.y = 3.05;
  cabinRoof.rotation.y = Math.PI / 4;
  cabin.add(cabinRoof);
  const door = new THREE.Mesh(new THREE.BoxGeometry(0.85, 1.35, 0.12), woodDark);
  door.position.set(0, 0.75, 1.32);
  cabin.add(door);
  const window = new THREE.Mesh(new THREE.BoxGeometry(0.9, 0.75, 0.1), new THREE.MeshStandardMaterial({ color: 0xffd98a, emissive: 0xffb84d, emissiveIntensity: 0.55 }));
  window.position.set(1.05, 1.35, 1.32);
  cabin.add(window);
  const chimney = new THREE.Mesh(new THREE.BoxGeometry(0.55, 1.5, 0.55), stone);
  chimney.position.set(-0.9, 3.35, -0.4);
  cabin.add(chimney);
  cabin.position.set(-1.2, 1.0, -0.6);
  cabin.rotation.y = 0.18;
  scene.add(cabin);

  // Wooden bridge (front-right)
  const bridge = new THREE.Group();
  const deck = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.35, 1.35), wood);
  deck.position.y = 0.0;
  bridge.add(deck);
  for (let i = -2; i <= 2; i++) {
    const plank = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.12, 1.35), woodDark);
    plank.position.set(i * 1.05, 0.22, 0);
    bridge.add(plank);
  }
  for (const side of [-0.62, 0.62]) {
    const rail = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.18, 0.18), woodDark);
    rail.position.set(0, 0.55, side);
    bridge.add(rail);
    for (let i = -2; i <= 2; i++) {
      const post = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.55, 0.18), woodDark);
      post.position.set(i * 1.05, 0.35, side);
      bridge.add(post);
    }
  }
  bridge.position.set(3.4, 1.35, 3.4);
  bridge.rotation.y = -0.55;
  scene.add(bridge);

  // Pine forest (back-left and right)
  function pine(x, z, s, tone) {
    const g = new THREE.Group();
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.22 * s, 0.3 * s, 1.1 * s, 8), bark);
    trunk.position.y = 0.55 * s;
    g.add(trunk);
    const layers = [
      { r: 1.15 * s, h: 1.35 * s, y: 1.45 * s },
      { r: 0.9 * s, h: 1.1 * s, y: 2.25 * s },
      { r: 0.62 * s, h: 0.95 * s, y: 3.0 * s }
    ];
    for (const l of layers) {
      const cone = new THREE.Mesh(new THREE.ConeGeometry(l.r, l.h, 10), tone ? leaf : leaf2);
      cone.position.y = l.y;
      g.add(cone);
    }
    g.position.set(x, 1.0, z);
    g.rotation.y = 0.7854;
    scene.add(g);
  }
  pine(-5.8, -3.4, 1.15, true);
  pine(-3.4, -4.6, 0.95, false);
  pine(-6.6, -1.2, 0.85, true);
  pine(2.2, -4.8, 1.05, false);
  pine(7.0, -2.2, 0.9, true);
  pine(-1.8, -5.4, 0.8, false);

  // Rocks and small shrubs
  for (let i = 0; i < 7; i++) {
    const rock = new THREE.Mesh(new THREE.DodecahedronGeometry(0.35 + (i % 3) * 0.12, 0), stone);
    rock.position.set(-6 + i * 1.9, 1.05, 2.2 + (i % 2) * 1.1);
    rock.rotation.set(i * 0.4, i * 0.7, i * 0.2);
    scene.add(rock);
  }
  for (let i = 0; i < 5; i++) {
    const shrub = new THREE.Mesh(new THREE.SphereGeometry(0.42, 8, 6), leaf2);
    shrub.position.set(-5.2 + i * 1.35, 1.25, -2.2 + (i % 2) * 1.4);
    shrub.scale.y = 0.75;
    scene.add(shrub);
  }

  // Floating debris / small rocks under island
  for (let i = 0; i < 5; i++) {
    const pebble = new THREE.Mesh(new THREE.DodecahedronGeometry(0.5 + i * 0.08, 0), stone);
    pebble.position.set(-5 + i * 2.4, -8.5 - (i % 2) * 1.2, -2 + (i % 3) * 2.2);
    pebble.rotation.set(i * 0.5, i * 0.9, i * 0.3);
    scene.add(pebble);
  }

  // Clouds
  for (let i = 0; i < 4; i++) {
    const cloud = new THREE.Group();
    for (let j = 0; j < 3; j++) {
      const puff = new THREE.Mesh(new THREE.SphereGeometry(0.9 + j * 0.35, 10, 8), new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 1 }));
      puff.position.set(j * 1.1 - 1.1, j * 0.25, 0);
      cloud.add(puff);
    }
    cloud.position.set(-14 + i * 9, 13 + (i % 2) * 2.2, -8 + (i % 3) * 5);
    scene.add(cloud);
  }

  return { scene, camera };
}