

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xdde4ea);

  const camera = new THREE.PerspectiveCamera(38, 1024 / 768, 0.1, 100);
  camera.position.set(4.2, 3.4, 6.4);
  camera.lookAt(0, 1.35, 0);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(14, 10),
    new THREE.MeshStandardMaterial({ color: 0xc9ccd2, roughness: 0.95, metalness: 0.0 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = 0;
  floor.receiveShadow = true;
  scene.add(floor);

  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(1.55, 0.62, 28, 64),
    new THREE.MeshStandardMaterial({ color: 0xe07a2f, roughness: 0.42, metalness: 0.08 })
  );
  ring.position.set(-0.55, 1.55, 0);
  ring.rotation.x = Math.PI / 2;
  ring.rotation.y = 0.42;
  ring.castShadow = true;
  ring.receiveShadow = true;
  scene.add(ring);

  const sphere = new THREE.Mesh(
    new THREE.SphereGeometry(0.78, 32, 24),
    new THREE.MeshStandardMaterial({ color: 0x3f9d4e, roughness: 0.5, metalness: 0.05 })
  );
  sphere.position.set(1.55, 0.78, 1.35);
  sphere.castShadow = true;
  sphere.receiveShadow = true;
  scene.add(sphere);

  const key = new THREE.DirectionalLight(0xffffff, 1.35);
  key.position.set(4.5, 6.5, 4.0);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.camera.near = 0.5;
  key.shadow.camera.far = 20;
  key.shadow.camera.left = -6;
  key.shadow.camera.right = 6;
  key.shadow.camera.top = 6;
  key.shadow.camera.bottom = -6;
  key.shadow.bias = -0.0004;
  scene.add(key);

  const fill = new THREE.DirectionalLight(0xbfd0e8, 0.45);
  fill.position.set(-5, 3, -4);
  scene.add(fill);

  const ambient = new THREE.HemisphereLight(0xe8eef6, 0x9aa0a8, 0.55);
  scene.add(ambient);

  const rim = new THREE.DirectionalLight(0xcfd8e6, 0.35);
  rim.position.set(-2, 4, -5);
  scene.add(rim);

  return { scene, camera };
}