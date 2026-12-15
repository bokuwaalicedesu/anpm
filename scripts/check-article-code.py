"""Inspect locally generated article HTML using sandboxed, offline Chromium."""

import argparse
import json
from hashlib import sha256
from pathlib import Path

from playwright.sync_api import sync_playwright

GL_PROBE = """
(() => {
  const record = window.__studyGL = {draws:0, links:[], samples:[], renderer:null};
  let last = -1e4;
  for (const kind of ['WebGLRenderingContext','WebGL2RenderingContext']) {
    const proto = window[kind]?.prototype;
    if (!proto) continue;
    const link = proto.linkProgram;
    proto.linkProgram = function(program) {
      const result = link.call(this, program);
      record.links.push({ok:this.getProgramParameter(program,this.LINK_STATUS), log:this.getProgramInfoLog(program)});
      const ext=this.getExtension('WEBGL_debug_renderer_info');
      record.renderer=ext ? this.getParameter(ext.UNMASKED_RENDERER_WEBGL) : this.getParameter(this.RENDERER);
      return result;
    };
    for (const op of ['drawArrays', 'drawElements']) {
      const draw = proto[op];
      proto[op] = function(...args) {
        const result = draw.apply(this,args);
        record.draws++;
        if (performance.now() - last > 380 && record.samples.length < 10) {
          last=performance.now();
          const colors=[];
          for(const u of [.2,.5,.8]) for(const v of [.2,.5,.8]){
            const pixel=new Uint8Array(4);
            this.readPixels(Math.floor(this.drawingBufferWidth*u),Math.floor(this.drawingBufferHeight*v),1,1,this.RGBA,this.UNSIGNED_BYTE,pixel);
            colors.push(Array.from(pixel.slice(0,3)).join(','));
          }
          record.samples.push({ms:performance.now(), colors});
        }
        return result;
      };
    }
  }
})();
"""


def render(browser, name, document, dest):
    context = browser.new_context(
        viewport={"width": 960, "height": 540},
        service_workers="block",
        accept_downloads=False,
    )
    page = context.new_page()
    page.set_default_timeout(2500)
    errors, blocked = [], []
    url = "https://anpm-artifact.invalid/" + name + ".html"

    def serve(route):
        if route.request.url == url and route.request.resource_type == "document":
            route.fulfill(
                status=200,
                body=document,
                content_type="text/html",
                headers={
                    "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'"
                },
            )
        else:
            blocked.append(route.request.url)
            route.abort()

    context.route("**/*", serve)
    page.on("pageerror", lambda error: errors.append(str(error)))
    if name == "shader":
        page.add_init_script(GL_PROBE)
    page.goto(url, timeout=15000)
    page.wait_for_timeout(1100)
    result = {
        "title": page.title(),
        "errors": errors,
        "blocked_subrequests": blocked,
        "buttons": page.get_by_role("button").all_text_contents(),
        "selects": page.locator("select").count(),
        "canvases": page.locator("canvas").count(),
    }
    page.screenshot(path=str(dest / (name + ".png")), timeout=20000)
    if name == "shader":
        page.wait_for_timeout(2200)
        probe = page.evaluate("window.__studyGL")
        result["webgl"] = probe
        samples = [tuple(entry["colors"]) for entry in probe["samples"]]
        result["spatial_variation"] = any(len(set(frame)) > 1 for frame in samples)
        result["temporal_variation"] = len(set(samples)) > 1
    else:
        result["initial_text"] = page.locator("body").inner_text()[:5000]
        result["control_labels"] = page.locator("button,input,select").evaluate_all(
            "(xs)=>xs.map(e=>({tag:e.tagName,type:e.type,id:e.id,text:e.innerText,name:e.name,placeholder:e.placeholder}))"
        )
        match_btn = page.locator("#matchBtn")
        plants, conditions = page.locator("[data-plant]"), page.locator("[data-stress]")
        result_box = page.locator("#result")
        if (
            match_btn.count() == 1
            and result_box.count() == 1
            and min(plants.count(), conditions.count()) >= 2
        ):
            match_btn.click()
            result["no_input_feedback"] = result_box.inner_text()
            result["matches"] = []
            for i in (0, 1):
                plant = plants.nth(i).get_attribute("data-plant")
                condition = conditions.nth(i).get_attribute("data-stress")
                plants.nth(i).click()
                conditions.nth(i).click()
                match_btn.click()
                message = result_box.inner_text()
                result["matches"].append(
                    {
                        "plant": plant,
                        "condition": condition,
                        "message": message,
                        "visible": result_box.is_visible(),
                        "includes_bound_inputs": plant.casefold() in message.casefold()
                        and condition.casefold() in message.casefold(),
                    }
                )
            page.screenshot(path=str(dest / "plant-match.png"), timeout=20000)
    context.close()
    return result


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("artifact_dir", type=Path)
    ap.add_argument("--output-dir", type=Path, required=True)
    args = ap.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    result = {
        "scope": "Playwright/Chromium, renderer sandbox on, fresh context, network blocked. Software WebGL at 960x540. No claim for native desktop GPU frame rate.",
        "cases": {},
    }
    with sync_playwright() as p:
        browser = p.chromium.launch(
            chromium_sandbox=True,
            args=["--use-gl=angle", "--use-angle=swiftshader", "--enable-webgl"],
        )
        result["chromium_version"] = browser.version
        for name in ("plant", "shader"):
            file = args.artifact_dir / (name + ".html")
            if file.is_file():
                data = file.read_bytes()
                row = render(browser, name, data, args.output_dir)
                row["sha256"] = sha256(data).hexdigest()
                result["cases"][name] = row
        browser.close()
    with (args.output_dir / "browser.json").open("x") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)
        f.write("\n")


if __name__ == "__main__":
    main()
