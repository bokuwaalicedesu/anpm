

export function createScene(THREE) {
  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x1b2a4a);
  scene.fog = new THREE.Fog(0x1b2a4a, 40, 120);

  const camera = new THREE.PerspectiveCamera(45, 1024 / 768, 0.1, 200);
  camera.position.set(14, 10, 18);
  camera.lookAt(0, 2.5, 0);

  const hemi = new THREE.HemisphereLight(0xffd9a0, 0x0e2a3a, 0.55);
  scene.add(hemi);
  const sun = new THREE.DirectionalLight(0xffb36b, 1.1);
  sun.position.set(-8, 12, 6);
  scene.add(sun);
  const beacon = new THREE.PointLight(0xffc46b, 2.2, 30);
  beacon.position.set(0, 7.2, 0);
  scene.add(beacon);

  const water = new THREE.Mesh(
    new THREE.PlaneGeometry(160, 160, 48, 48),
    new THREE.MeshStandardMaterial({ color: 0x0f4a5a, roughness: 0.35, metalness: 0.55 })
  );
  water.rotation.x = -Math.PI / 2;
  water.position.y = -1.2;
  scene.add(water);

  const island = new THREE.Mesh(
    new THREE.CylinderGeometry(5.2, 7.2, 2.4, 24),
    new THREE.MeshStandardMaterial({ color: 0x6b5a4a, roughness: 0.95 })
  );
  island.position.y = -0.4;
  scene.add(island);

  const rock = new THREE.Mesh(
    new THREE.DodecahedronGeometry(1.4, 0),
    new THREE.MeshStandardMaterial({ color: 0x4a3f36, roughness: 1 })
  );
  rock.position.set(3.2, 1.0, 1.6);
  rock.scale.set(1.4, 0.8, 1.1);
  scene.add(rock);

  const stripes = [0xe8e0d0, 0xb23a2e];
  const tower = new THREE.Group();
  for (let i = 0; i < 6; i++) {
    const seg = new THREE.Mesh(
      new THREE.CylinderGeometry(1.05 - i * 0.06, 1.15 - i * 0.06, 1.05, 20),
      new THREE.MeshStandardMaterial({ color: stripes[i % 2], roughness: 0.6 })
    );
    seg.position.y = 1.05 + i * 1.05;
    tower.add(seg);
  }
  const cap = new THREE.Mesh(
    new THREE.ConeGeometry(1.35, 1.1, 20),
    new THREE.MeshStandardMaterial({ color: 0x2a2a33, roughness: 0.5 })
  );
  cap.position.y = 7.35;
  tower.add(cap);
  const lamp = new THREE.Mesh(
    new THREE.SphereGeometry(0.42, 16, 12),
    new THREE.MeshStandardMaterial({ color: 0xffd27a, emissive: 0xffb84d, emissiveIntensity: 2.4 })
  );
  lamp.position.y = 6.55;
  tower.add(lamp);
  tower.position.set(0, 1.0, 0);
  scene.add(tower);

  const glow = new THREE.Mesh(
    new THREE.SphereGeometry(1.15, 16, 12),
    new THREE.MeshBasicMaterial({ color: 0xffd27a, transparent: true, opacity: 0.18 })
  );
  glow.position.set(0, 7.55, 0);
  scene.add(glow);

  const moon = new THREE.Mesh(
    new THREE.SphereGeometry(1.1, 20, 16),
    new THREE.MeshBasicMaterial({ color: 0xf4e6c8 })
  );
  moon.position.set(-18, 14, -22);
  scene.add(moon);

  return { scene, camera };
}