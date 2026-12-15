

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x87b5d6);
  scene.fog = new THREE.Fog(0x87b5d6, 60, 160);

  const camera = new THREE.PerspectiveCamera(42, 1024 / 768, 0.1, 300);
  camera.position.set(0, 26, 58);
  camera.lookAt(0, 6, 0);

  const hemi = new THREE.HemisphereLight(0xcfe8ff, 0x5a7a4a, 0.9);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xfff2d0, 1.35);
  sun.position.set(-28, 42, 18);
  scene.add(sun);
  const fill = new THREE.DirectionalLight(0xbfd7ff, 0.35);
  fill.position.set(30, 12, -20);
  scene.add(fill);

  const island = new THREE.Group();
  scene.add(island);

  const rockMat = new THREE.MeshStandardMaterial({ color: 0x8a6f55, roughness: 0.95, metalness: 0.02 });
  const grassMat = new THREE.MeshStandardMaterial({ color: 0x4f8f3f, roughness: 0.9 });
  const dirtMat = new THREE.MeshStandardMaterial({ color: 0x6b4f37, roughness: 1 });
  const waterMat = new THREE.MeshStandardMaterial({ color: 0x2f7fa8, roughness: 0.25, metalness: 0.05, transparent: true, opacity: 0.86 });
  const foamMat = new THREE.MeshStandardMaterial({ color: 0xe8f6ff, roughness: 0.6 });
  const woodMat = new THREE.MeshStandardMaterial({ color: 0x7a4f2d, roughness: 0.85 });
  const woodDark = new THREE.MeshStandardMaterial({ color: 0x5a3a22, roughness: 0.9 });
  const stoneMat = new THREE.MeshStandardMaterial({ color: 0xb8b0a4, roughness: 0.8 });
  const stoneDark = new THREE.MeshStandardMaterial({ color: 0x8f867a, roughness: 0.85 });
  const castleMat = new THREE.MeshStandardMaterial({ color: 0xd8c7a8, roughness: 0.75 });
  const roofMat = new THREE.MeshStandardMaterial({ color: 0x7a3f3a, roughness: 0.7 });
  const pineTrunk = new THREE.MeshStandardMaterial({ color: 0x5a3a22, roughness: 0.9 });
  const pineLeaf = new THREE.MeshStandardMaterial({ color: 0x2f6b3a, roughness: 0.85 });
  const pineLeaf2 = new THREE.MeshStandardMaterial({ color: 0x3f7d45, roughness: 0.85 });

  const topY = 0;
  const islandRadius = 24;
  const underside = new THREE.Mesh(new THREE.ConeGeometry(islandRadius, 18, 24, 1), rockMat);
  underside.position.y = -9;
  underside.rotation.x = Math.PI;
  island.add(underside);

  const top = new THREE.Mesh(new THREE.CylinderGeometry(islandRadius, islandRadius * 0.92, 4, 28), grassMat);
  top.position.y = -2;
  island.add(top);

  const dirtLayer = new THREE.Mesh(new THREE.CylinderGeometry(islandRadius * 0.86, islandRadius * 0.78, 2.2, 28), dirtMat);
  dirtLayer.position.y = -4.4;
  island.add(dirtLayer);

  const moat = new THREE.Mesh(new THREE.CylinderGeometry(islandRadius * 0.62, islandRadius * 0.62, 0.7, 28), waterMat);
  moat.position.y = 0.05;
  island.add(moat);

  const moatRim = new THREE.Mesh(new THREE.TorusGeometry(islandRadius * 0.62, 1.1, 10, 40), stoneMat);
  moatRim.rotation.x = Math.PI / 2;
  moatRim.position.y = 0.35;
  island.add(moatRim);

  const castle = new THREE.Group();
  castle.position.set(0, 0.6, -2);
  island.add(castle);

  const keep = new THREE.Mesh(new THREE.BoxGeometry(9, 7, 8), castleMat);
  keep.position.y = 3.5;
  castle.add(keep);

  const keepRoof = new THREE.Mesh(new THREE.ConeGeometry(6.4, 4, 4), roofMat);
  keepRoof.position.y = 9.2;
  keepRoof.rotation.y = Math.PI / 4;
  castle.add(keepRoof);

  const towerPositions = [
    [-6.5, 0, -5.5],
    [6.5, 0, -5.5],
    [-6.5, 0, 5.5],
    [6.5, 0, 5.5]
  ];
  towerPositions.forEach(([x, y, z]) => {
    const tower = new THREE.Mesh(new THREE.CylinderGeometry(1.7, 2.1, 8, 10), stoneMat);
    tower.position.set(x, 4, z);
    castle.add(tower);
    const cap = new THREE.Mesh(new THREE.ConeGeometry(2.2, 3, 10), roofMat);
    cap.position.set(x, 9.6, z);
    castle.add(cap);
  });

  const gate = new THREE.Mesh(new THREE.BoxGeometry(4.5, 5, 2.4), stoneDark);
  gate.position.set(0, 2.5, 7.2);
  castle.add(gate);

  const bridge = new THREE.Group();
  bridge.position.set(0, 0.55, 12.5);
  island.add(bridge);
  const bridgeDeck = new THREE.Mesh(new THREE.BoxGeometry(5.2, 0.55, 9.5), woodMat);
  bridgeDeck.position.y = 0.35;
  bridge.add(bridgeDeck);
  const bridgeRailL = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.9, 9.5), woodDark);
  bridgeRailL.position.set(-2.35, 0.95, 0);
  bridge.add(bridgeRailL);
  const bridgeRailR = new THREE.Mesh(new THREE.BoxGeometry(0.45, 0.9, 9.5), woodDark);
  bridgeRailR.position.set(2.35, 0.95, 0);
  bridge.add(bridgeRailR);
  for (let i = 0; i < 5; i++) {
    const plank = new THREE.Mesh(new THREE.BoxGeometry(5.2, 0.18, 0.9), woodMat);
    plank.position.set(0, 0.05, -4.2 + i * 1.9);
    bridge.add(plank);
  }

  const lake = new THREE.Mesh(new THREE.CylinderGeometry(5.2, 5.2, 0.45, 24), waterMat);
  lake.position.set(-13.5, 0.18, 8.5);
  island.add(lake);
  const lakeRim = new THREE.Mesh(new THREE.TorusGeometry(5.2, 0.55, 8, 32), stoneDark);
  lakeRim.rotation.x = Math.PI / 2;
  lakeRim.position.set(-13.5, 0.35, 8.5);
  island.add(lakeRim);

  const waterfall = new THREE.Group();
  waterfall.position.set(13.5, 0, 8.5);
  island.add(waterfall);
  const falls = new THREE.Mesh(new THREE.BoxGeometry(3.4, 7.5, 1.6), new THREE.MeshStandardMaterial({ color: 0x9fd8e8, roughness: 0.35, transparent: true, opacity: 0.82 }));
  falls.position.set(0, -3.2, 0);
  waterfall.add(falls);
  const fallsTop = new THREE.Mesh(new THREE.BoxGeometry(3.8, 1.1, 2.2), stoneMat);
  fallsTop.position.set(0, 1.15, 0);
  waterfall.add(fallsTop);
  const fallsBase = new THREE.Mesh(new THREE.CylinderGeometry(2.6, 3.1, 0.8, 18), foamMat);
  fallsBase.position.set(0, -7.2, 0);
  waterfall.add(fallsBase);

  const pines = [
    [-8, 0, -10, 1.0],
    [-4, 0, -13, 0.85],
    [7, 0, -11, 1.1],
    [11, 0, -6, 0.9],
    [-11, 0, -4, 0.95],
    [3, 0, -8, 0.8],
    [-2, 0, 12, 0.9],
    [9, 0, 3, 0.85]
  ];
  pines.forEach(([x, y, z, s], i) => {
    const pine = new THREE.Group();
    pine.position.set(x, 0.2, z);
    pine.scale.setScalar(s);
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.45, 0.6, 2.4, 8), pineTrunk);
    trunk.position.y = 1.2;
    pine.add(trunk);
    const layers = 3;
    for (let l = 0; l < layers; l++) {
      const radius = 2.4 - l * 0.55;
      const cone = new THREE.Mesh(new THREE.ConeGeometry(radius, 2.6, 10), i % 2 === 0 ? pineLeaf : pineLeaf2);
      cone.position.y = 2.6 + l * 1.55;
      pine.add(cone);
    }
    island.add(pine);
  });

  const rocks = [
    [-16, 0, -9, 1.2],
    [15, 0, -10, 1.0],
    [-17, 0, 2, 0.9],
    [16, 0, 1, 1.1]
  ];
  rocks.forEach(([x, y, z, s]) => {
    const rock = new THREE.Mesh(new THREE.DodecahedronGeometry(1.1, 0), rockMat);
    rock.position.set(x, 0.35, z);
    rock.scale.setScalar(s);
    rock.rotation.set(0.4, 0.7, 0.2);
    island.add(rock);
  });

  const clouds = [
    [-18, 18, -12, 1.0],
    [14, 20, -8, 1.2],
    [0, 22, 18, 0.9]
  ];
  clouds.forEach(([x, y, z, s]) => {
    const cloud = new THREE.Group();
    cloud.position.set(x, y, z);
    cloud.scale.setScalar(s);
    const puffMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.9 });
    const puffs = [
      [0, 0, 0, 2.2],
      [-2.2, 0.4, 0.4, 1.6],
      [2.2, 0.3, -0.3, 1.7],
      [0.4, 1.1, 0.2, 1.4]
    ];
    puffs.forEach(([px, py, pz, r]) => {
      const puff = new THREE.Mesh(new THREE.SphereGeometry(r, 12, 10), puffMat);
      puff.position.set(px, py, pz);
      cloud.add(puff);
    });
    scene.add(cloud);
  });

  const undersideTip = new THREE.Mesh(new THREE.ConeGeometry(4.5, 7, 12), rockMat);
  undersideTip.position.set(0, -18.5, 0);
  undersideTip.rotation.x = Math.PI;
  island.add(undersideTip);

  const undersideCrystal = new THREE.Mesh(new THREE.OctahedronGeometry(1.6, 0), new THREE.MeshStandardMaterial({ color: 0x7fd0e8, roughness: 0.3, metalness: 0.2 }));
  undersideCrystal.position.set(0, -15.5, 0);
  island.add(undersideCrystal);

  return { scene, camera };
}