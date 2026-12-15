export export 1:
function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xdde3ea);
  scene.fog = new THREE.Fog(0xdde3ea, 8, 18);

  const camera = new THREE.PerspectiveCamera(38, 1024 / 768, 0.1, 50);
  camera.position.set(3.2, 2.4, 5.4);
  camera.lookAt(0.2, 1.15, 0);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(14, 10),
    new THREE.MeshStandardMaterial({ color: 0xc9ccd2, roughness: 0.95, metalness: 0.02 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = 0;
  floor.receiveShadow = true;
  scene.add(floor);

  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(1.05, 0.34, 28, 64),
    new THREE.MeshStandardMaterial({ color: 0xff8a2a, roughness: 0.42, metalness: 0.08 })
  );
  ring.position.set(-0.55, 1.05, -0.35);
  ring.rotation.set(0.18, 0.55, 0.12);
  ring.castShadow = true;
  ring.receiveShadow = true;
  scene.add(ring);

  const sphere = new THREE.Mesh(
    new THREE.SphereGeometry(0.52, 40, 28),
    new THREE.MeshStandardMaterial({ color: 0x1f4fd8, roughness: 0.28, metalness: 0.18 })
  );
  sphere.position.set(1.05, 0.52, 1.05);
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

  const fill = new THREE.DirectionalLight(0xbfd0ff, 0.55);
  fill.position.set(-4, 3, -2);
  scene.add(fill);

  const rim = new THREE.DirectionalLight(0xffffff, 0.9);
  rim.position.set(-2, 4, -5);
  scene.add(rim);

  const ambient = new THREE.HemisphereLight(0xe8eef7, 0x8a8f99, 0.55);
  scene.add(ambient);

  const shadowCatcher = new THREE.Mesh(
    new THREE.PlaneGeometry(6, 6),
    new THREE.ShadowMaterial({ opacity: 0.28, color: 0x1a2230 })
  );
  shadowCatcher.rotation.x = -Math.PI / 2;
  shadowCatcher.position.set(0.1, 0.01, 0.2);
  shadowCatcher.receiveShadow = true;
  scene.add(shadowCatcher);

  return { scene, camera };
}

export { createScene };