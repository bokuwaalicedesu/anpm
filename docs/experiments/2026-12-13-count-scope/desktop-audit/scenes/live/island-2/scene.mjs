

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x87b7d9);
  scene.fog = new THREE.Fog(0x87b7d9, 60, 160);

  const camera = new THREE.PerspectiveCamera(42, 1024 / 768, 0.1, 300);
  camera.position.set(0, 18, 46);
  camera.lookAt(0, 4, 0);

  const hemi = new THREE.HemisphereLight(0xcfe8ff, 0x5a6b4a, 0.9);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xfff2d0, 1.35);
  sun.position.set(-18, 28, 14);
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0xbfd7ff, 0.35);
  fill.position.set(20, 10, -18);
  scene.add(fill);

  const island = new THREE.Group();
  scene.add(island);

  const rockMat = new THREE.MeshStandardMaterial({ color: 0x8a6f55, roughness: 0.95, metalness: 0.02 });
  const grassMat = new THREE.MeshStandardMaterial({ color: 0x4f8f4a, roughness: 0.9 });
  const moatMat = new THREE.MeshStandardMaterial({ color: 0x2f6f8f, roughness: 0.35, metalness: 0.05 });
  const waterMat = new THREE.MeshStandardMaterial({ color: 0x3f8fb0, roughness: 0.25, metalness: 0.1 });
  const woodMat = new THREE.MeshStandardMaterial({ color: 0x7a4f2d, roughness: 0.85 });
  const woodDark = new THREE.MeshStandardMaterial({ color: 0x5a3a22, roughness: 0.9 });
  const stoneMat = new THREE.MeshStandardMaterial({ color: 0xb8b0a4, roughness: 0.8 });
  const stoneDark = new THREE.MeshStandardMaterial({ color: 0x8f867a, roughness: 0.85 });
  const roofMat = new THREE.MeshStandardMaterial({ color: 0x3f6f5a, roughness: 0.75 });
  const pineTrunk = new THREE.MeshStandardMaterial({ color: 0x5a3a22, roughness: 0.9 });
  const pineLeaf = new THREE.MeshStandardMaterial({ color: 0x2f6b3f, roughness: 0.85 });
  const pineLeaf2 = new THREE.MeshStandardMaterial({ color: 0x3f7f4a, roughness: 0.85 });
  const waterfallMat = new THREE.MeshStandardMaterial({ color: 0x9fd8e8, roughness: 0.2, metalness: 0.05, transparent: true, opacity: 0.82 });

  const base = new THREE.Mesh(new THREE.CylinderGeometry(16, 11, 7, 28, 1), rockMat);
  base.position.y = -3.5;
  island.add(base);

  const underside = new THREE.Mesh(new THREE.ConeGeometry(11, 9, 28), rockMat);
  underside.position.y = -11.5;
  underside.rotation.x = Math.PI;
  island.add(underside);

  const top = new THREE.Mesh(new THREE.CylinderGeometry(16, 16, 1.2, 28), grassMat);
  top.position.y = 0.6;
  island.add(top);

  const moat = new THREE.Mesh(new THREE.CylinderGeometry(10.5, 10.5, 0.55, 28), moatMat);
  moat.position.y = 1.05;
  island.add(moat);

  const moatRim = new THREE.Mesh(new THREE.TorusGeometry(10.5, 0.55, 10, 28), stoneDark);
  moatRim.rotation.x = Math.PI / 2;
  moatRim.position.y = 1.35;
  island.add(moatRim);

  const castle = new THREE.Group();
  castle.position.set(0, 1.35, -1.5);
  island.add(castle);

  const keep = new THREE.Mesh(new THREE.BoxGeometry(6.2, 4.2, 5.2), stoneMat);
  keep.position.y = 2.1;
  castle.add(keep);

  const keepRoof = new THREE.Mesh(new THREE.ConeGeometry(4.4, 2.4, 4), roofMat);
  keepRoof.position.y = 5.4;
  keepRoof.rotation.y = Math.PI / 4;
  castle.add(keepRoof);

  const towerPositions = [
    [-4.2, 0, -3.2],
    [4.2, 0, -3.2],
    [-4.2, 0, 3.2],
    [4.2, 0, 3.2]
  ];
  towerPositions.forEach(([x, y, z], i) => {
    const tower = new THREE.Mesh(new THREE.CylinderGeometry(1.15, 1.35, 5.4, 12), stoneMat);
    tower.position.set(x, 2.7, z);
    castle.add(tower);
    const cap = new THREE.Mesh(new THREE.ConeGeometry(1.55, 2.1, 12), roofMat);
    cap.position.set(x, 6.35, z);
    castle.add(cap);
    const window = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.9, 0.2), stoneDark);
    window.position.set(x, 3.1, z + (z > 0 ? 1.18 : -1.18));
    castle.add(window);
  });

  const bridge = new THREE.Group();
  bridge.position.set(0, 1.35, 7.2);
  island.add(bridge);
  const bridgeDeck = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.55, 7.2), woodMat);
  bridgeDeck.position.y = 0.35;
  bridge.add(bridgeDeck);
  const railLeft = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.9, 7.2), woodDark);
  railLeft.position.set(-1.55, 0.95, 0);
  bridge.add(railLeft);
  const railRight = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.9, 7.2), woodDark);
  railRight.position.set(1.55, 0.95, 0);
  bridge.add(railRight);
  for (let i = 0; i < 5; i++) {
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.18, 1.15, 8), woodDark);
    post.position.set(-1.55, 1.35, -3.2 + i * 1.6);
    bridge.add(post);
    const post2 = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.18, 1.15, 8), woodDark);
    post2.position.set(1.55, 1.35, -3.2 + i * 1.6);
    bridge.add(post2);
  }

  const lake = new THREE.Mesh(new THREE.CylinderGeometry(4.4, 4.4, 0.45, 24), waterMat);
  lake.position.set(-6.5, 1.05, 5.5);
  island.add(lake);

  const waterfall = new THREE.Group();
  waterfall.position.set(6.2, 0.2, 5.8);
  island.add(waterfall);
  const falls = new THREE.Mesh(new THREE.BoxGeometry(2.4, 5.6, 1.1), waterfallMat);
  falls.position.set(0, -1.4, 0);
  waterfall.add(falls);
  const fallsBase = new THREE.Mesh(new THREE.CylinderGeometry(1.7, 1.7, 0.35, 18), waterMat);
  fallsBase.position.set(0, -4.15, 0);
  waterfall.add(fallsBase);

  const pinePositions = [
    [-9.5, 0, -6.5],
    [-7.8, 0, -8.2],
    [-5.6, 0, -6.8],
    [8.8, 0, -6.2],
    [6.6, 0, -8.0],
    [10.2, 0, -4.8],
    [-10.5, 0, 2.8],
    [9.8, 0, 1.8]
  ];
  pinePositions.forEach(([x, y, z], i) => {
    const pine = new THREE.Group();
    pine.position.set(x, 1.2, z);
    island.add(pine);
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.36, 1.5, 8), pineTrunk);
    trunk.position.y = 0.75;
    pine.add(trunk);
    const layers = 3;
    for (let j = 0; j < layers; j++) {
      const radius = 1.35 - j * 0.38;
      const cone = new THREE.Mesh(new THREE.ConeGeometry(radius, 1.55, 10), j % 2 === 0 ? pineLeaf : pineLeaf2);
      cone.position.y = 1.55 + j * 0.95;
      pine.add(cone);
    }
  });

  const path = new THREE.Mesh(new THREE.CylinderGeometry(1.15, 1.15, 0.18, 18), woodDark);
  path.position.set(0, 1.18, 2.8);
  path.rotation.x = Math.PI / 2;
  path.scale.set(1, 1, 3.2);
  island.add(path);

  const clouds = new THREE.Group();
  scene.add(clouds);
  const cloudMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 1 });
  const cloudPositions = [
    [-22, 16, -18],
    [18, 18, -12],
    [-8, 20, 20],
    [24, 15, 14]
  ];
  cloudPositions.forEach(([x, y, z], i) => {
    const cloud = new THREE.Group();
    cloud.position.set(x, y, z);
    clouds.add(cloud);
    for (let j = 0; j < 4; j++) {
      const puff = new THREE.Mesh(new THREE.SphereGeometry(1.15 + j * 0.35, 12, 10), cloudMat);
      puff.position.set(j * 1.35 - 2.1, j * 0.35, j * 0.55);
      puff.scale.set(1.35, 0.72, 1.0);
      cloud.add(puff);
    }
  });

  const birds = new THREE.Group();
  scene.add(birds);
  const birdMat = new THREE.MeshStandardMaterial({ color: 0x2b2b2b, roughness: 0.8 });
  for (let i = 0; i < 3; i++) {
    const bird = new THREE.Group();
    bird.position.set(-8 + i * 7, 13 + i * 1.4, -6 + i * 3);
    birds.add(bird);
    const wingL = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.08, 0.35), birdMat);
    wingL.position.x = -0.55;
    wingL.rotation.z = 0.35;
    bird.add(wingL);
    const wingR = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.08, 0.35), birdMat);
    wingR.position.x = 0.55;
    wingR.rotation.z = -0.35;
    bird.add(wingR);
  }

  return { scene, camera };
}
