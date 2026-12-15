import * as THREE from "three";

const MAX_NODES = 8192;
const MAX_VERTICES = 2_000_000;
const MAX_GEOMETRY_BYTES = 96 * 1024 * 1024;
const MAX_SHADOW_TEXELS = 8 * 1024 * 1024;

function safeMessage(error) {
  return String(error?.message ?? error).slice(0, 2048);
}

function describeContext(gl) {
  const debug = gl.getExtension("WEBGL_debug_renderer_info");
  const vendor = gl.getParameter(debug ? debug.UNMASKED_VENDOR_WEBGL : gl.VENDOR);
  const renderer = gl.getParameter(debug ? debug.UNMASKED_RENDERER_WEBGL : gl.RENDERER);
  const name = vendor + " " + renderer;
  const software = /swiftshader|llvmpipe|lavapipe|softpipe|software rasterizer|microsoft basic render driver|warp\b/i.test(name);
  const hardware = !software && debug && /nvidia|geforce|radeon|intel\(r\)|intel.*graphics|apple [am]\d|adreno|mali/i.test(name);
  return {
    backend: software ? "software" : hardware ? "hardware" : "unverified",
    webgl: {
      vendor, renderer, version: gl.getParameter(gl.VERSION),
      shading_language: gl.getParameter(gl.SHADING_LANGUAGE_VERSION),
      unmasked: Boolean(debug), antialias: gl.getContextAttributes().antialias,
      max_texture_size: gl.getParameter(gl.MAX_TEXTURE_SIZE),
    },
  };
}

function inspectScene(scene) {
  const pending = [scene];
  const visited = new Set();
  const buffers = new Set();
  let vertices = 0, geometryBytes = 0, shadowTexels = 0, lights = 0, meshes = 0;
  while (pending.length) {
    const item = pending.pop();
    if (!item?.isObject3D || visited.has(item)) throw new Error("Invalid or cyclic scene graph");
    visited.add(item);
    if (visited.size + pending.length + item.children.length > MAX_NODES) throw new Error("Scene exceeds node limit");
    for (const child of item.children) pending.push(child);
    if (item.isLight) {
      lights++;
      if (item.castShadow && item.shadow) {
        const {x,y} = item.shadow.mapSize;
        if (![x,y].every(v => Number.isInteger(v) && v > 0 && v <= 2048)) throw new Error("Shadow size exceeds limit");
        shadowTexels += x * y * (item.isPointLight ? 6 : 1);
      }
    }
    if (item.isMesh) meshes++;
    if (!item.geometry) continue;
    const geometry = item.geometry;
    const count = geometry.attributes.position?.count ?? 0;
    const instances = item.isInstancedMesh ? item.count : 1;
    vertices += count * instances;
    if (!Number.isSafeInteger(vertices) || vertices > MAX_VERTICES) throw new Error("Scene exceeds vertex limit");
    for (const attr of [geometry.index, ...Object.values(geometry.attributes)]) {
      const buffer = attr?.array?.buffer ?? attr?.data?.array?.buffer;
      if (buffer && !buffers.has(buffer)) {
        buffers.add(buffer);
        geometryBytes += buffer.byteLength;
      }
    }
    if (geometryBytes > MAX_GEOMETRY_BYTES) throw new Error("Scene exceeds geometry buffer limit");
  }
  if (shadowTexels > MAX_SHADOW_TEXELS) throw new Error("Shadow maps exceed pixel budget");
  return { nodes: visited.size, meshes, lights, draw_vertices: vertices, geometry_buffer_bytes: geometryBytes };
}

self.addEventListener("message", async ({ data: { width, height, probe, port } }) => {
  // Capture private capabilities before importing the model's code.
  const respond = port.postMessage.bind(port);
  const report = { width, height, three_revision: THREE.REVISION, javascript_errors: [], webgl_errors: [] };
  const note = (list, error) => { if (list.length < 12) list.push(safeMessage(error)); };
  self.addEventListener("error", event => note(report.javascript_errors, event.message));
  self.addEventListener("unhandledrejection", event => note(report.javascript_errors, event.reason));
  let stage = "webgl_init";
  try {
    const canvas = new OffscreenCanvas(width, height);
    const gl = canvas.getContext("webgl2", { antialias: true, alpha: false, powerPreference: "low-power" });
    if (!gl) throw new Error("WebGL2 context creation failed");
    Object.assign(report, describeContext(gl));
    const readError = gl.getError.bind(gl);
    const finish = gl.finish.bind(gl);
    const lost = gl.isContextLost.bind(gl);
    const frame = canvas.transferToImageBitmap.bind(canvas);
    const noError = gl.NO_ERROR;
    const renderer = new THREE.WebGLRenderer({ canvas, context: gl, antialias: true });
    renderer.setSize(width, height, false);
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.debug.onShaderError = (context, program, vertex, fragment) => {
      for (const msg of [context.getProgramInfoLog(program), context.getShaderInfoLog(vertex), context.getShaderInfoLog(fragment)]) {
        if (msg) note(report.webgl_errors, msg);
      }
      if (!report.webgl_errors.length) note(report.webgl_errors, "Shader program failed to link");
    };
    report.shadows = renderer.shadowMap.enabled;
    if (probe) {
      respond({ ok: true, report: { ...report, status: "probed" } });
      return;
    }
    // CanvasTexture scenes often use document.createElement("canvas"). In a worker
    // that operation can be fulfilled by a real OffscreenCanvas. No scene objects are supplied.
    const createCanvas = (tag) => {
      if (tag !== "canvas") throw new Error("Only canvas creation is available in this worker");
      return new OffscreenCanvas(300, 150);
    };
    self.document = Object.freeze({ createElement: createCanvas, createElementNS: (_ns, tag) => createCanvas(tag) });
    const render = renderer.render.bind(renderer);
    const hasInstance = Function.prototype.call.bind(Function.prototype[Symbol.hasInstance]);
    const sleep = self.setTimeout.bind(self);
    stage = "module_load";
    const modulePath = "/generated.mjs";
    const generated = await import(/* @vite-ignore */ modulePath);
    stage = "contract";
    if (typeof generated.createScene !== "function") throw new Error("Missing export function createScene(THREE)");
    stage = "create_scene";
    const result = await generated.createScene(THREE);
    stage = "contract";
    if (!result || !hasInstance(THREE.Scene, result.scene) || !hasInstance(THREE.Camera, result.camera)) {
      throw new Error("createScene must return a THREE.Scene and a THREE.Camera");
    }
    stage = "scene_limits";
    report.scene = inspectScene(result.scene);
    stage = "render";
    render(result.scene, result.camera);
    finish();
    for (let i=0; i<16; i++) {
      const error = readError();
      if (error === noError) break;
      note(report.webgl_errors, "gl.getError 0x" + error.toString(16));
    }
    if (lost()) note(report.webgl_errors, "WebGL context lost");
    await new Promise(resolve => sleep(resolve, 0));
    if (report.webgl_errors.length || report.javascript_errors.length) throw new Error("Scene reported rendering errors");
    const bitmap = frame();
    respond({ ok: true, report: { ...report, status: "rendered" }, bitmap }, [bitmap]);
  } catch (error) {
    const list = stage === "webgl_init" ? report.webgl_errors : report.javascript_errors;
    note(list, error);
    respond({ ok: false, report: { ...report, status: stage + "_error", error: safeMessage(error) } });
  }
}, { once: true });
