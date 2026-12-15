export function createScene(THREE) {
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(40, 4/3, 0.1, 100);
  camera.position.set(0,0,8);
  camera.lookAt(0,0,0);
  const cone = new THREE.Mesh(new THREE.ConeGeometry(0.6,1.6,16),new THREE.MeshBasicMaterial({color:0x0000ff}));
  cone.position.set(-1.4,0,0);
  const block = new THREE.Mesh(new THREE.BoxGeometry(1.2,1.2,1.2),new THREE.MeshBasicMaterial({color:0xff0000}));
  block.position.set(1.4,0,0);
  scene.add(cone,block);
  return {scene,camera};
}
