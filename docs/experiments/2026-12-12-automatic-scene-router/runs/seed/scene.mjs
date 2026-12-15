

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x1a1d2e);

  const camera = new THREE.PerspectiveCamera(45, 1024 / 768, 0.1, 100);
  camera.position.set(0, 2.2, 6);
  camera.lookAt(0, 0.8, 0);

  const ambient = new THREE.AmbientLight(0xffffff, 0.55);
  scene.add(ambient);

  const key = new THREE.DirectionalLight(0xffffff, 1.1);
  key.position.set(4, 6, 5);
  scene.add(key);

  const fill = new THREE.DirectionalLight(0x88aaff, 0.35);
  fill.position.set(-5, 3, -4);
  scene.add(fill);

  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(12, 12),
    new THREE.MeshStandardMaterial({ color: 0x2a2f45, roughness: 0.9, metalness: 0.1 })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = -1.2;
  scene.add(ground);

  const cone = new THREE.Mesh(
    new THREE.ConeGeometry(0.9, 2.2, 32),
    new THREE.MeshStandardMaterial({ color: 0x2f6df6, roughness: 0.35, metalness: 0.25 })
  );
  cone.position.set(-1.6, -0.1, 0);
  scene.add(cone);

  const cube = new THREE.Mesh(
    new THREE.BoxGeometry(1.6, 1.6, 1.6),
    new THREE.MeshStandardMaterial({ color: 0xe23b3b, roughness: 0.4, metalness: 0.2 })
  );
  cube.position.set(1.6, -0.4, 0);
  scene.add(cube);

  const rim = new THREE.Mesh(
    new THREE.TorusGeometry(2.6, 0.05, 8, 64),
    new THREE.MeshStandardMaterial({ color: 0x3a4160, roughness: 0.6 })
  );
  rim.rotation.x = Math.PI / 2;
  rim.position.y = -1.18;
  scene.add(rim);

  return { scene, camera };
}