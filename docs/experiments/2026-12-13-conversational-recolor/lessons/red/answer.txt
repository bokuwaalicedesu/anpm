

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x87ceeb);

  const camera = new THREE.PerspectiveCamera(45, 1024 / 768, 0.1, 100);
  camera.position.set(0, 4, 10);
  camera.lookAt(0, 2, 0);

  const ground = new THREE.Mesh(
    new THREE.PlaneGeometry(20, 20),
    new THREE.MeshLambertMaterial({ color: 0x4a7c3a })
  );
  ground.rotation.x = -Math.PI / 2;
  ground.position.y = 0;
  scene.add(ground);

  const house = new THREE.Mesh(
    new THREE.BoxGeometry(4, 3, 4),
    new THREE.MeshLambertMaterial({ color: 0xc0392b })
  );
  house.position.set(0, 1.5, 0);
  scene.add(house);

  const roof = new THREE.Mesh(
    new THREE.ConeGeometry(3.2, 2, 4),
    new THREE.MeshLambertMaterial({ color: 0x7b241c })
  );
  roof.position.set(0, 4, 0);
  roof.rotation.y = Math.PI / 4;
  scene.add(roof);

  const door = new THREE.Mesh(
    new THREE.BoxGeometry(1, 1.8, 0.2),
    new THREE.MeshLambertMaterial({ color: 0x3e2723 })
  );
  door.position.set(0, 0.9, 2.05);
  scene.add(door);

  const window = new THREE.Mesh(
    new THREE.BoxGeometry(1.2, 1.2, 0.2),
    new THREE.MeshLambertMaterial({ color: 0xffe08a })
  );
  window.position.set(1.2, 1.8, 2.05);
  scene.add(window);

  const window2 = window.clone();
  window2.position.set(-1.2, 1.8, 2.05);
  scene.add(window2);

  const sun = new THREE.Mesh(
    new THREE.SphereGeometry(0.8, 16, 16),
    new THREE.MeshBasicMaterial({ color: 0xffd54f })
  );
  sun.position.set(-6, 6, -4);
  scene.add(sun);

  const light = new THREE.DirectionalLight(0xffffff, 1.2);
  light.position.set(5, 8, 6);
  scene.add(light);
  scene.add(new THREE.AmbientLight(0xffffff, 0.4));

  return { scene, camera };
}