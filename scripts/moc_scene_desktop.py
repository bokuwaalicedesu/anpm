"""Native scene-generation dialog. Model inference and rasterization run in a child process."""
from datetime import datetime
import json
from math import ceil
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import tkinter as tk
from tkinter import ttk

from moc_native_grounded import grounded_library_path
from desktop_sizes import format_size
from desktop_style import BG, FONT, INK, MUTED, PANEL, duration, flat_button, label
from path_native_client import STATE


ROOT = Path(__file__).resolve().parents[1]
STUDIES = ROOT / "docs/experiments"
STUDY_MODE = "ANPM only · original studio"
STUDIO_CHECKPOINT = STUDIES / "2026-12-12-scene-router-transfer/verified-store"
MODES = {"ANPM enabled": "anpm-enabled", "Inkling only": "inkling-only", "ANPM only": "anpm-only",
         STUDY_MODE: "anpm-only"}


def examples():
    result = {}
    for key, folder in (("Studio still life", "studio-anpm-enabled"), ("Lighthouse", "island-1728-anpm-enabled")):
        file = STUDIES / "2026-12-12-scene-rendering" / folder / "prompt.txt"
        if file.is_file():
            result[key] = file.read_text().strip()
    panel = STUDIES / "2026-12-12-scene-pathways/panel.json"
    if panel.is_file():
        for case in json.loads(panel.read_text())["cases"]:
            if case.get("expected") == "local" and case.get("colors"):
                title = ", ".join(f"{value} {name}" for name, value in case["colors"].items())
                if case["id"] == "reworded":
                    title += " · different wording"
                result[title[:1].upper() + title[1:]] = case["prompt"]
    return result


def read_receipt(folder, name):
    try:
        return json.loads((folder / name).read_text())
    except (OSError, ValueError):
        return {}


def scene_details(generation, rendering, learning):
    rows = []
    if generation:
        rows.extend([("Answer route", generation.get("route") or generation.get("status", "Unavailable")),
                     ("Generation or graph execution", duration(generation.get("wall_ms")))])
        if generation.get("prompt_positions") is not None:
            rows.append(("Inkling prompt / decode positions",
                         f"{generation['prompt_positions']} / {generation.get('decode_positions', '—')}"))
    budget = generation.get("token_budget") or {}
    effective = budget.get("effective", generation.get("max_tokens"))
    if (type(effective) is int and generation.get("engine_route") not in ("moc", "deferred")
            and (budget or generation.get("teacher_request_id") or generation.get("engine_route") == "inkling")):
        if budget:
            requested = budget.get("requested")
            setting = "Auto" if requested is None else f"{requested:,} requested"
            rows.append(("Teacher output budget", f"{setting} · up to {effective:,} tokens"))
        else:
            rows.append(("Teacher output budget", f"Up to {effective:,} tokens"))
        if type(budget.get("context_size")) is int:
            context = [f'{budget["context_size"]:,} positions per slot']
            if type(budget.get("prompt_tokens")) is int:
                context.append(f'{budget["prompt_tokens"]:,} estimated prompt tokens')
            if type(budget.get("reserve")) is int:
                context.append(f'{budget["reserve"]:,} reserved')
            rows.append(("Model context", " · ".join(context)))
        sampled = budget.get("sampled")
        if sampled is None:
            sampled = (generation.get("engine_timings") or {}).get("predicted_n")
        if type(sampled) is int:
            rows.append(("Sampled output", f"{sampled:,} tokens"))
    feedback = generation.get("router_feedback") or {}
    if feedback:
        rows.append(("Router teaching", str(feedback.get("decision", "Unavailable"))))
        if feedback.get("reason"):
            rows.append(("Router teaching reason", feedback["reason"]))
    if rendering:
        rows.append(("Rendering", duration(rendering.get("sandbox", {}).get("wall_ms"))))
        if rendering.get("backend"):
            rows.append(("Renderer", f"{rendering['backend']} · {rendering.get('width')} × {rendering.get('height')}"))
    if learning:
        rows.append(("Learning decision", str(learning.get("decision", "See learning.json"))))
        if learning.get("reason"):
            rows.append(("Why the scene lesson was withheld", learning["reason"]))
        if learning.get("elapsed_ms") is not None:
            rows.append(("Qualification and admission", duration(learning["elapsed_ms"])))
        if learning.get("graph_id"):
            rows.append(("Admitted graph", learning["graph_id"]))
            rows.append(("Admitted structure", f"{learning['nodes']} nodes · {learning['edges']} connections · "
                         f"{format_size(learning['graph_bytes'], exact=True)}"))
        if learning.get("editable_ports"):
            rows.append(("Learned color inputs", "\n".join(
                f"{p['noun']} · {p['geometry']} · material {p['material_id']} · #{p['teacher_rgb']:06x}"
                for p in learning["editable_ports"])))
        if learning.get("validation_render_ms") is not None:
            rows.append(("Second render within qualification", duration(learning["validation_render_ms"])))
    graph = generation.get("scene") or {}
    edit = generation.get("scene_edit") or {}
    if edit:
        rows.append(("Requested edit", str(edit.get("reason") or edit.get("connection") or "Change the selected scene")))
        for key, title in (("scope","Validated scope"),("parent_revision","Source revision"),("claim_id","Teaching record"),
                           ("mesh_id","Target mesh node"),("material_id","Target material node"),("teacher_calls","Teacher calls")):
            if edit.get(key) is not None:
                rows.append((title, str(edit[key])))
        keep = edit.get("preservation") or {}
        if keep:
            rows.append(("Objects in this edit",
                         f"Recolor the {edit['noun']}. Keep the {keep['protected_target']} unchanged."))
            rows.append(("Protected mesh and material",
                         f"Mesh {keep['protected_mesh_id']} · material {keep['protected_material_id']}"))
            rows.append(("Preservation evidence", str(keep["source"])))
            if keep.get("rule"):
                rows.append(("Learned preservation rule", keep["rule"]))
    revision = generation.get("scene_revision") or {}
    if revision and isinstance(revision, dict):
        rows.append(("Conversation revision", str(revision.get("id") or revision.get("revision_id") or revision)))
    if graph.get("graph_id"):
        rows.append(("Selected graph", graph["graph_id"]))
    binding = graph.get("binding_evidence", {})
    if binding.get("kind") == "typed_constraints":
        rows.append(("How the wording matched", "Same objects, placement, camera, shadow and background"))
        roles = {obj["material_id"]: obj["noun"] for obj in binding["objects"]}
        phrases = {"front": "in front of", "right": "to the right of", "left": "to the left of"}
        relations = []
        for edge in binding["relations"]:
            subject = roles[edge["subject"]]
            target = roles[edge["target"]] if edge["target_type"] == "material" else edge["target"]
            relations.append(f"{subject} {phrases.get(edge['relation'], edge['relation'])} {target}")
        rows.append(("Matched relationships", "\n".join(relations)))
    elif binding.get("learned_rule"):
        rows.append(("How the wording matched", "Teacher-verified scene relation"))
        rows.append(("Router generation", str(binding.get("router_generation", "Unavailable"))))
    elif binding.get("kind") == "fixed_composition":
        rows.append(("How the wording matched", "Original prompt and canvas size matched the admitted composition"))
        rows.append(("Graph inputs", "Stored scene parameters · no editable color inputs"))
    elif binding.get("kind") == "conversation_material_template":
        rows.append(("How the wording matched", "This conversation's previous image matched every scene constraint."))
        changes = binding["changed_ports"]
        change = ", ".join(f"{port['noun']}  #{port['before_rgb']:06x} → #{port['after_rgb']:06x}" for port in changes)
        rows.append(("Material edit", change or "All bound colors already match"))
        rows.append(("Other material inputs preserved", str(binding["preserved_ports"])))
    elif binding.get("kind") == "material_template":
        rows.append(("How the wording matched", "Admitted wording with named material inputs"))
    if graph.get("nodes") is not None:
        rows.append(("Graph structure", f"{len(graph['nodes'])} nodes · {len(graph.get('edges', []))} connections"))
    if graph.get("graph_bytes") is not None:
        rows.append(("Packed graph", format_size(graph['graph_bytes'], exact=True)))
    changes = {edit["material_id"]: edit["rgb"] for edit in graph.get("overrides", [])}
    materials = []
    for mesh in graph.get("ports", []):
        mid = mesh["material_id"]
        original = mesh.get("color")
        value = changes.get(mid, original)
        if isinstance(value, int):
            color = f"#{value:06x}"
            if mid in changes and isinstance(original, int):
                color = f"#{original:06x} → {color}"
            materials.append(f"{mesh.get('object') or 'mesh'} · {mesh.get('geometry')} · material {mid} · {color}")
    if materials:
        rows.append(("Mesh materials", "\n".join(materials)))
    for rec, label in ((generation, "Reason"), (rendering, "Renderer detail")):
        reason = rec.get("error") or rec.get("reason")
        if reason:
            rows.append((label, str(reason)))
    return rows


class SceneDialog:
    def __init__(self, parent, prompt, *, store=None, run_root=None, open_graph=None, conversation=None):
        self.conversation = conversation
        self.render_context = None
        self.open_graph = open_graph
        self.result_graph = None
        self.run_mode = None
        self.store = getattr(store, "path", store)
        self.run_root = Path(run_root) if run_root else STATE / "experiments/scene-images"
        self.process = self.timer = self.folder = self.photo = None
        self.teaching_timer = None
        self.last_review_run = None
        self.teacher_display = None
        self.window = tk.Toplevel(parent)
        self.window.title("ANPM · Render image")
        self.window.geometry("1010x670")
        self.window.minsize(760, 520)
        self.window.configure(bg=BG)
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(1, weight=1)
        self.window.protocol("WM_DELETE_WINDOW", self.hide)
        controls = tk.Frame(self.window, bg=PANEL, padx=12, pady=8)
        controls.grid(row=0, column=0, sticky="ew", padx=12, pady=(12, 6))
        controls.columnconfigure(0, weight=1)
        label(controls, "Scene prompt", bold=True).grid(row=0, column=0, sticky="w")
        self.prompt = tk.Text(controls, width=50, height=3, wrap="word", font=(FONT, 11), undo=True)
        self.prompt.grid(row=1, column=0, sticky="ew", pady=(3, 8))
        self.set_prompt(prompt)
        bar = tk.Frame(controls, bg=PANEL)
        bar.grid(row=2, column=0, sticky="ew")
        self.choices = examples()
        picker = tk.Menubutton(bar, text="Examples ▾", relief="flat", bg=BG, font=(FONT, 10), padx=8, pady=4)
        menu = tk.Menu(picker, tearoff=False)
        picker.configure(menu=menu)
        for title, text in self.choices.items():
            menu.add_command(label=title, command=lambda value=text: self.set_prompt(value))
        picker.pack(side="left")
        label(bar, "Inference mode", padx=8).pack(side="left")
        self.mode = ttk.Combobox(bar, values=list(MODES), state="readonly", width=26)
        self.mode.current(0)
        self.mode.pack(side="left")
        label(bar, "Output tokens", padx=8).pack(side="left")
        self.budget = ttk.Combobox(bar, values=("Auto", "512", "1024", "1728", "3072", "6144"),
                                   state="readonly", width=6)
        self.budget.current(0)
        self.budget.pack(side="left")
        self.mode.bind("<<ComboboxSelected>>", lambda _: self.budget.configure(
            state="disabled" if MODES[self.mode.get()] == "anpm-only" else "readonly"))
        self.generate = flat_button(bar, "Render PNG", self.start, primary=True)
        self.generate.pack(side="right")
        body = ttk.Panedwindow(self.window, orient="horizontal")
        body.grid(row=1, column=0, sticky="nsew", padx=12, pady=5)
        self.preview = tk.Label(body, bg="#e7ebe8", fg=MUTED, text="PNG preview", font=(FONT, 13))
        body.add(self.preview, weight=3)
        info = tk.Frame(body, bg=PANEL, padx=10, pady=6)
        body.add(info, weight=2)
        info.rowconfigure(1, weight=1)
        info.columnconfigure(0, weight=1)
        label(info, "Run details", bold=True).grid(row=0, column=0, sticky="ew")
        self.details = tk.Text(info, width=34, wrap="word", font=(FONT, 10), bd=0, padx=4, pady=6, fg=INK)
        self.details.grid(row=1, column=0, sticky="nsew")
        self.details.tag_configure("heading", font=(FONT, 10, "bold"), foreground=MUTED)
        scroll = ttk.Scrollbar(info, command=self.details.yview)
        scroll.grid(row=1, column=1, sticky="ns")
        self.details.configure(yscrollcommand=scroll.set, state="disabled")
        foot = tk.Frame(self.window, bg=BG, padx=12, pady=7)
        foot.grid(row=2, column=0, sticky="ew")
        foot.columnconfigure(0, weight=1)
        self.status = tk.StringVar(self.window, value="Ready")
        label(foot, bg=BG, textvariable=self.status, bold=True).grid(row=0, column=0, sticky="ew")
        self.location = tk.StringVar(self.window)
        ttk.Entry(foot, textvariable=self.location, state="readonly").grid(row=1, column=0, sticky="ew")
        self.inspect_graph = flat_button(foot, "Show graph in Memory", self.show_graph)
        if self.open_graph:
            self.inspect_graph.grid(row=0, column=1, padx=(6, 0))
        self.inspect_graph.configure(state="disabled")
        self.open_assets = flat_button(foot, "Open asset folder", self.show_folder)
        self.open_assets.grid(row=1, column=1, padx=(6, 0))
        self.open_assets.configure(state="disabled")
        self.window.bind("<Map>", lambda event: self.refresh_teaching() if event.widget is self.window else None, add="+")
        self.window.bind("<Destroy>", lambda event: self.stop_review_timer() if event.widget is self.window else None, add="+")
        chat = self.conversation() if self.conversation else None
        if chat:
            cid, previous = chat.scene_context()
            if previous:
                folder = Path(previous)
                last = read_receipt(folder, "inference.json")
                if last.get("router_feedback") and (last.get("scene_revision") or {}).get("conversation_id") == cid:
                    # Reopening a chat can review its most recent teaching receipt without generating again.
                    self.folder = folder
                    self.last_review_run = (last, scene_details(last, read_receipt(folder, "renderer.json"),
                                                               read_receipt(folder, "learning.json")))
                    self.write(self.last_review_run[1])
                    self.location.set(str(folder))
                    self.open_assets.configure(state="normal")
                    self.status.set("Previous render in this conversation")
                    try:
                        picture = tk.PhotoImage(master=self.window,file=str(folder/"scene.png"))
                        factor = max(1,ceil(picture.width()/565),ceil(picture.height()/405))
                        self.photo = picture.subsample(factor,factor)
                        self.preview.configure(image=self.photo,text="")
                    except tk.TclError:
                        self.status.set("Previous render receipt")
                    self.refresh_teaching()

    def stop_review_timer(self):
        if self.teaching_timer is not None:
            self.window.after_cancel(self.teaching_timer)
            self.teaching_timer = None

    def refresh_teaching(self):
        from moc_scene_teaching_view import scene_review, teaching_fields
        self.stop_review_timer()
        if self.process or self.last_review_run is None:
            return
        generation,rows = self.last_review_run
        feedback = generation.get("router_feedback")
        if not feedback:
            return
        review = scene_review(self.store or STATE/"pathways", feedback, generation.get("teacher_request_id"),
                              request_id=generation.get("request_id"))
        if review:
            current = teaching_fields(review)
            if current != self.teacher_display:
                self.teacher_display = current
                prefix = [row for row in rows if row[0] not in ("Router teaching", "Router teaching reason")]
                self.write(prefix[:3] + current + prefix[3:])
            if review["state"] == "pending":
                self.teaching_timer = self.window.after(1800,self.refresh_teaching)

    def set_prompt(self, text):
        self.prompt.delete("1.0", "end")
        self.prompt.insert("1.0", text)

    def hide(self):
        if self.process is None:
            self.window.destroy()
        else:
            self.window.withdraw()

    def close(self):
        if self.timer is not None:
            self.window.after_cancel(self.timer)
            self.timer = None
        if self.process is not None and self.process.poll() is None:
            try:
                os.killpg(self.process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        if self.window.winfo_exists():
            self.window.destroy()

    def start(self):
        if self.process:
            return
        self.stop_review_timer()
        self.last_review_run = self.teacher_display = None
        prompt = self.prompt.get("1.0", "end-1c").strip()
        if not 0 < len(prompt) <= 4096:
            self.status.set("Enter a scene prompt of 1–4,096 characters.")
            return
        try:
            self.run_root.mkdir(parents=True, exist_ok=True)
            prefix = datetime.now().strftime("%Y%m%d-%H%M%S-")
            job = Path(tempfile.mkdtemp(dir=self.run_root, prefix=prefix))
            self.folder = job / "assets"
            self.run_mode = self.mode.get()
            mode = MODES[self.run_mode]
            store = self.store
            if self.run_mode == STUDY_MODE:
                store = STUDIO_CHECKPOINT
                if not (store / "scene-pathways-v1").is_dir():
                    raise OSError("The original studio study checkpoint is unavailable.")
            args = [str(grounded_library_path().with_name("anpm-scene")), "--mode", mode, "--prompt", prompt,
                    "--out", str(self.folder), "--backend", "software"]
            chat = self.conversation() if getattr(self, "conversation", None) and self.run_mode != STUDY_MODE else None
            self.render_context = chat.scene_context() if chat else None
            if self.render_context is not None:
                chat_id, previous = self.render_context
                args.extend(["--conversation-id", chat_id])
                if previous:
                    args.extend(["--parent-run", previous])
            if mode != "anpm-only" and self.budget.get() != "Auto":
                args.extend(["--max-tokens", self.budget.get()])
            if store is not None and mode != "inkling-only":
                args.extend(["--store", str(store)])
            with (job / "run.log").open("wb") as log:
                self.process = subprocess.Popen(args, cwd=ROOT, stdin=subprocess.DEVNULL,
                                                stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                                                env=dict(os.environ, ANPM_DESKTOP_NATIVE_QUEUE="1"))
        except (OSError, KeyError) as exc:
            self.status.set(f"Could not start the run. {exc}")
            return
        self.generate.configure(state="disabled")
        self.result_graph = None
        self.inspect_graph.configure(state="disabled")
        self.photo = None
        self.preview.configure(image="", text="Waiting for the renderer…")
        self.write([])
        self.location.set(str(self.folder))
        self.open_assets.configure(state="normal")
        self.status.set("Running " + self.mode.get())
        self.timer = self.window.after(120, self.poll)

    def write(self, rows):
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        for key, value in rows:
            self.details.insert("end", key + "\n", "heading")
            self.details.insert("end", str(value) + "\n\n")
        self.details.configure(state="disabled")

    def poll(self):
        self.timer = None
        code = self.process.poll()
        if code is None:
            self.timer = self.window.after(140, self.poll)
            return
        self.process = None
        self.generate.configure(state="normal")
        generation, rendering, learning = [read_receipt(self.folder, name) for name in
                                           ("inference.json", "renderer.json", "learning.json")]
        rows = scene_details(generation, rendering, learning)
        if self.run_mode == STUDY_MODE:
            rows.insert(0, ("Memory source", "Original studio experiment · one frozen graph"))
        if code == 0:
            self.result_graph = (generation.get("scene") or {}).get("graph_id") or learning.get("graph_id")
            if self.result_graph and self.open_graph and self.run_mode != STUDY_MODE:
                self.inspect_graph.configure(state="normal")
            try:
                original = tk.PhotoImage(master=self.window, file=str(self.folder / "scene.png"))
                scale = max(1, ceil(original.width()/565), ceil(original.height()/405))
                self.photo = original.subsample(scale, scale)
                self.preview.configure(image=self.photo, text="")
                self.status.set("Rendered PNG")
                chat = self.conversation() if self.conversation and self.render_context else None
                if chat:
                    parent = self.folder if generation.get("scene_revision") else None
                    if not chat.remember_render(self.render_context, parent):
                        rows.append(("Conversation", "A newer scene or a new conversation was selected while rendering."))
            except tk.TclError as exc:
                rows.append(("Preview unavailable", str(exc)))
                self.status.set("PNG preview unavailable")
        else:
            self.preview.configure(image="", text="No PNG produced")
            if code == 2 and generation.get("status") == "deferred":
                self.status.set("ANPM deferred")
            elif generation.get("finish_reason") in ("limit", "length"):
                self.status.set("Inkling reached the output token limit")
            else:
                self.status.set("Run failed")
            if self.status.get() == "Run failed":
                with (self.folder.parent / "run.log").open("rb") as stream:
                    stream.seek(0, 2)
                    stream.seek(max(0, stream.tell()-1800))
                    rows.append(("Process output", stream.read().decode("utf-8", errors="replace")))
        self.write(rows)
        self.last_review_run = (generation, rows)
        self.refresh_teaching()

    def show_graph(self):
        if self.open_graph and self.result_graph:
            if self.open_graph(self.result_graph):
                self.window.withdraw()
            else:
                self.status.set("The selected scene could not be opened in personal Memory.")

    def show_folder(self):
        folder = self.folder if self.folder.is_dir() else self.folder.parent
        command = shutil.which("wslview") or shutil.which("xdg-open")
        try:
            if command:
                subprocess.Popen([command, str(folder)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
            elif shutil.which("explorer.exe"):
                result = subprocess.run(["wslpath", "-w", str(folder)], check=True, capture_output=True, text=True, timeout=3)
                subprocess.Popen(["explorer.exe", result.stdout.strip()], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                self.status.set("Copy the asset folder path below.")
        except (OSError, subprocess.SubprocessError):
            self.status.set("Copy the asset folder path below.")
