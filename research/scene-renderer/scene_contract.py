"""Explicit input contract for the scene-generation entry point."""

LEGACY_CONTRACT = (
    "Write one JavaScript ES module for a static Three.js image. Export a synchronous function "
    "createScene(THREE) that returns { scene, camera }. The caller supplies THREE and renders at "
    "the requested aspect ratio. Define the geometry, materials, lighting, camera and composition "
    "yourself. Use only local Three.js primitives and APIs; use procedural textures if needed. "
    "No imports, asset URLs, renderer, animation, HTML or explanatory prose. Keep the module under 500 tokens. Start directly with export function createScene(THREE)."
)

# This is presentation guidance only. Inkling still chooses every object, dimension and camera.
CONTRACT = (
    "Write one JavaScript ES module for a static Three.js image. Export a synchronous function "
    "createScene(THREE) that returns { scene, camera }. The caller supplies THREE and renders "
    "at the requested aspect ratio. Choose the geometry, materials, lighting, poses and camera "
    "yourself. Compose the image so every requested feature is clearly recognizable. Check "
    "surface heights and overlap. Frame the whole subject including its underside with open space "
    "on all sides. Use clear silhouettes and distinct, material-appropriate colors. For variation "
    "use fixed coordinates or arithmetic on loop indices. Never use Math.random(), time or UUIDs. "
    "Use concise Three.js primitives and local procedural textures as needed. No imports, asset URLs, renderer, "
    "animation, HTML or explanatory prose. Start directly with export function createScene(THREE)."
)


def request_text(prompt, width, height):
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Enter a nonempty image request")
    if any(type(n) is not int or not 1 <= n <= 2048 for n in (width, height)) or width*height > 2097152:
        raise ValueError("Scene dimensions exceed the rendering budget")
    request = f"{CONTRACT}\nFrame: {width} × {height} pixels.\nScene request:\n{prompt}"
    if len(request) > 4096:
        raise ValueError("The scene request and output contract must fit the harness's 4096-character input")
    return request
