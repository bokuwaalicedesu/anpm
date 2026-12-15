

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xdde3ea);
  scene.fog = new THREE.Fog(0xdde3ea, 8, 22);

  const camera = new THREE.PerspectiveCamera(38, 1024 / 768, 0.1, 100);
  camera.position.set(3.2, 2.4, 5.4);
  camera.lookAt(0, 1.35, 0);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(18, 18),
    new THREE.MeshStandardMaterial({ color: 0xc9ccd2, roughness: 0.95, metalness: 0.02 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = 0;
  floor.receiveShadow = true;
  scene.add(floor);

  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(1.15, 0.34, 28, 64),
    new THREE.MeshStandardMaterial({ color: 0x7a4fd0, roughness: 0.42, metalness: 0.18 })
  );
  ring.position.set(-0.55, 1.55, -0.35);
  ring.rotation.x = 0.12;
  ring.rotation.y = 0.55;
  ring.castShadow = true;
  ring.receiveShadow = true;
  scene.add(ring);

  const sphere = new THREE.Mesh(
    new THREE.SphereGeometry(0.62, 40, 28),
    new THREE.MeshStandardMaterial({ color: 0xd23b3b, roughness: 0.38, metalness: 0.12 })
  );
  sphere.position.set(1.05, 0.62, 1.05);
  sphere.castShadow = true;
  sphere.receiveShadow = true;
  scene.add(sphere);

  const key = new THREE.DirectionalLight(0xffffff, 2.4);
  key.position.set(4, 6, 4);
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

  const fill = new THREE.HemisphereLight(0xcfd8ff, 0x8a8f99, 0.85);
  scene.add(fill);

  const rim = new THREE.DirectionalLight(0x9fb8ff, 0.9);
  rim.position.set(-4, 3, -3);
  scene.add(rim);

  return { scene, camera };
}