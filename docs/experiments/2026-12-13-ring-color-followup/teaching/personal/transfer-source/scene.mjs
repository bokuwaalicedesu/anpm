

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0xdde4ea);
  scene.fog = new THREE.Fog(0xdde4ea, 18, 42);

  const camera = new THREE.PerspectiveCamera(42, 1024 / 768, 0.1, 100);
  camera.position.set(4.2, 3.4, 7.2);
  camera.lookAt(0, 1.35, 0);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(26, 26),
    new THREE.MeshStandardMaterial({ color: 0xc9c9c9, roughness: 0.95, metalness: 0.02 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = 0;
  floor.receiveShadow = true;
  scene.add(floor);

  const ring = new THREE.Mesh(
    new THREE.TorusGeometry(1.55, 0.42, 28, 64),
    new THREE.MeshStandardMaterial({ color: 0x2f8f4e, roughness: 0.42, metalness: 0.08 })
  );
  ring.position.set(-0.55, 1.55, 0);
  ring.rotation.x = -0.12;
  ring.rotation.y = 0.28;
  ring.castShadow = true;
  ring.receiveShadow = true;
  scene.add(ring);

  const sphere = new THREE.Mesh(
    new THREE.SphereGeometry(0.62, 36, 24),
    new THREE.MeshStandardMaterial({ color: 0x2f6fd6, roughness: 0.28, metalness: 0.12 })
  );
  sphere.position.set(1.35, 0.62, 1.55);
  sphere.castShadow = true;
  sphere.receiveShadow = true;
  scene.add(sphere);

  const key = new THREE.DirectionalLight(0xffffff, 1.35);
  key.position.set(5, 7, 4);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.camera.near = 0.5;
  key.shadow.camera.far = 30;
  key.shadow.camera.left = -8;
  key.shadow.camera.right = 8;
  key.shadow.camera.top = 8;
  key.shadow.camera.bottom = -8;
  scene.add(key);

  const fill = new THREE.DirectionalLight(0xbfd4ff, 0.45);
  fill.position.set(-6, 4, -3);
  scene.add(fill);

  const rim = new THREE.DirectionalLight(0xfff2d8, 0.35);
  rim.position.set(-2, 5, -6);
  scene.add(rim);

  const ambient = new THREE.AmbientLight(0xcfd8e6, 0.55);
  scene.add(ambient);

  const shadowCatcher = new THREE.Mesh(
    new THREE.CircleGeometry(2.6, 48),
    new THREE.MeshStandardMaterial({ color: 0x9aa0a8, roughness: 1, metalness: 0 })
  );
  shadowCatcher.rotation.x = -Math.PI / 2;
  shadowCatcher.position.set(0.15, 0.012, 0.55);
  shadowCatcher.receiveShadow = true;
  scene.add(shadowCatcher);

  return { scene, camera };
}