

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x1a1a2e);

  const camera = new THREE.PerspectiveCamera(45, 1024 / 768, 0.1, 100);
  camera.position.set(0, 2, 6);
  camera.lookAt(0, 0, 0);

  const ambient = new THREE.AmbientLight(0xffffff, 0.5);
  scene.add(ambient);

  const directional = new THREE.DirectionalLight(0xffffff, 1.2);
  directional.position.set(5, 8, 5);
  scene.add(directional);

  const cube = new THREE.Mesh(
    new THREE.BoxGeometry(1.5, 1.5, 1.5),
    new THREE.MeshStandardMaterial({ color: 0xff3333, roughness: 0.6, metalness: 0.2 })
  );
  cube.position.set(1.2, 0.75, 0);
  scene.add(cube);

  const cone = new THREE.Mesh(
    new THREE.ConeGeometry(0.8, 2.2, 32),
    new THREE.MeshStandardMaterial({ color: 0x3366ff, roughness: 0.5, metalness: 0.3 })
  );
  cone.position.set(-1.4, 1.1, 0);
  scene.add(cone);

  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(8, 8),
    new THREE.MeshStandardMaterial({ color: 0x2a2a3a, roughness: 0.9 })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = 0;
  scene.add(ground);

  return { scene, camera };
}