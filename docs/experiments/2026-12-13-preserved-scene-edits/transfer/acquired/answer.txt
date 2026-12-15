

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xf3e6cf);

  const camera = new THREE.PerspectiveCamera(38, 1024 / 768, 0.1, 100);
  camera.position.set(0, 1.35, 6.2);
  camera.lookAt(0, 1.05, 0);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(14, 10),
    new THREE.MeshStandardMaterial({ color: 0x3a3a3d, roughness: 0.95, metalness: 0.05 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = 0;
  floor.receiveShadow = true;
  scene.add(floor);

  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(1.05, 0.28, 28, 64),
    new THREE.MeshStandardMaterial({ color: 0xd8d8dc, roughness: 0.18, metalness: 0.95 })
  );
  ring.position.set(0.55, 1.35, -0.35);
  ring.rotation.x = 0.08;
  ring.rotation.y = -0.18;
  ring.castShadow = true;
  ring.receiveShadow = true;
  scene.add(ring);

  const sphere = new THREE.Mesh(
    new THREE.SphereGeometry(0.62, 40, 28),
    new THREE.MeshStandardMaterial({ color: 0xe07a2f, roughness: 0.42, metalness: 0.08 })
  );
  sphere.position.set(-1.05, 0.62, 1.05);
  sphere.castShadow = true;
  sphere.receiveShadow = true;
  scene.add(sphere);

  const key = new THREE.DirectionalLight(0xfff1d8, 2.4);
  key.position.set(4.5, 5.2, 3.2);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.camera.near = 0.5;
  key.shadow.camera.far = 20;
  key.shadow.camera.left = -6;
  key.shadow.camera.right = 6;
  key.shadow.camera.top = 6;
  key.shadow.camera.bottom = -6;
  scene.add(key);

  const fill = new THREE.DirectionalLight(0xcfd8ff, 0.55);
  fill.position.set(-4.5, 2.2, -2.5);
  scene.add(fill);

  const rim = new THREE.DirectionalLight(0xffe0b0, 0.85);
  rim.position.set(-1.5, 3.4, -4.5);
  scene.add(rim);

  const ambient = new THREE.AmbientLight(0xffffff, 0.28);
  scene.add(ambient);

  const hemi = new THREE.HemisphereLight(0xf7ead2, 0x2a2a2e, 0.45);
  scene.add(hemi);

  return { scene, camera };
}