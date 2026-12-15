

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x9fd3e8);

  const camera = new THREE.PerspectiveCamera(45, 1024 / 768, 0.1, 100);
  camera.position.set(6, 5, 8);
  camera.lookAt(0, 1.5, 0);

  const hemi = new THREE.HemisphereLight(0xffffff, 0x4a6b3a, 0.9);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xfff2c8, 1.4);
  sun.position.set(5, 8, 6);
  scene.add(sun);

  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(14, 14),
    new THREE.MeshStandardMaterial({ color: 0x5fae4f, roughness: 1 })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = 0;
  scene.add(ground);

  const wall = new THREE.MeshStandardMaterial({ color: 0x2f8f3a, roughness: 0.85 });
  const roof = new THREE.MeshStandardMaterial({ color: 0x1f6f2a, roughness: 0.9 });
  const trim = new THREE.MeshStandardMaterial({ color: 0x0f3d1a, roughness: 0.8 });
  const windowMat = new THREE.MeshStandardMaterial({ color: 0xbfe8ff, roughness: 0.2, metalness: 0.1 });

  const house = new THREE.Group();
  const body = new THREE.Mesh(new THREE.BoxGeometry(4, 3, 3.4), wall);
  body.position.y = 1.5;
  house.add(body);

  const roofMesh = new THREE.Mesh(new THREE.ConeGeometry(3.1, 1.6, 4), roof);
  roofMesh.position.y = 3.8;
  roofMesh.rotation.y = Math.PI / 4;
  house.add(roofMesh);

  const door = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.8, 0.25), trim);
  door.position.set(0, 0.9, 1.72);
  house.add(door);

  const win1 = new THREE.Mesh(new THREE.BoxGeometry(1.1, 1.1, 0.2), windowMat);
  win1.position.set(-1.25, 1.7, 1.72);
  house.add(win1);
  const win2 = win1.clone();
  win2.position.set(1.25, 1.7, 1.72);
  house.add(win2);

  const chimney = new THREE.Mesh(new THREE.BoxGeometry(0.7, 1.4, 0.7), trim);
  chimney.position.set(1.1, 4.1, -0.6);
  house.add(chimney);

  scene.add(house);

  const treeMat = new THREE.MeshStandardMaterial({ color: 0x1f6f2a, roughness: 1 });
  const trunkMat = new THREE.MeshStandardMaterial({ color: 0x6b4a2a, roughness: 1 });
  const tree = new THREE.Group();
  const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.28, 1.2, 8), trunkMat);
  trunk.position.y = 0.6;
  tree.add(trunk);
  const leaves = new THREE.Mesh(new THREE.SphereGeometry(1.1, 12, 10), treeMat);
  leaves.position.y = 1.9;
  tree.add(leaves);
  tree.position.set(-4.5, 0, -1.5);
  scene.add(tree);

  const bushMat = new THREE.MeshStandardMaterial({ color: 0x3f9a4a, roughness: 1 });
  for (let i = 0; i < 4; i++) {
    const bush = new THREE.Mesh(new THREE.SphereGeometry(0.55, 10, 8), bushMat);
    bush.position.set(3.2 + i * 0.9, 0.45, 2.2 - i * 0.35);
    scene.add(bush);
  }

  return { scene, camera };
}