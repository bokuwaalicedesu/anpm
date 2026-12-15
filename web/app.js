/* ANPM Research Console — Interactive Frontend Controller */

const PAGE_META = {
  inference: {
    title: "Inference",
    subtitle: "Live pathway composition & native C++20 request telemetry",
  },
  memory: {
    title: "Pathway Memory",
    subtitle: "Interactive pathway constellation, packed opcodes & residency budget",
  },
  pipeline: {
    title: "Request Pipeline",
    subtitle: "Interactive ANPM ↔ Inkling architecture atlas & route flows",
  },
  learning: {
    title: "Learning Cycle",
    subtitle: "Live V2 learning coordinator, teaching queue & 5W lesson telemetry",
  },
  training: {
    title: "Training & Sleep",
    subtitle: "Sleep consolidation policy, triggers & continual training traces",
  },
  benchmarks: {
    title: "Benchmarks",
    subtitle: "Recorded measurements, paired timings & route comparisons",
  },
  experiments: {
    title: "Experiments",
    subtitle: "Archived study overviews, case-by-case evidence, methods & sources",
  },
};

const state = {
  page: "inference",
  examples: [],
  history: [],
  activeRun: null,
  liveStages: [],
  attachment: null, // {id, filename, size_label, url}
  activeSceneJob: null,
  activeTrainingJob: null,
  memory: null,
  memoryDomain: "ALL",
  memorySearch: "",
  selectedRecordKey: null,
  cortexDim: "3d",
  cortexStandalone: new URLSearchParams(window.location.search).get("view") === "cortex",
  memCam: { panX: 0, panY: 0, zoom: 1, yaw: 0.42, pitch: 0.28, dragging: false, dragMode: "orbit", lx: 0, ly: 0, moved: false },
  memNodes: [],
  memSynapses: [],
  memDomainFibers: [],
  memHoveredNode: null,
  memHoveredSynapse: null,
  memSynapsesOnly: false,
  memRafId: null,
  memActivePulses: [],
  memDepolarized: new Map(), // key -> { until, peak }
  memLiveSignalTimer: null,
  cortexChannel: typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("anpm-cortex-sync") : null,
  eventSource: null,
  pipeline: null,
  pipeSceneId: null,
  pipeRoute: "all",
  pipeZoom: 1,
  pipeSelectedNode: null,
  learning: null,
  learningTimer: null,
  learningTab: "lesson",
  learningFilter: "ALL",
  selectedLessonIdx: 0,
  training: null,
  studiesMeta: null,
  activeStudyId: null,
  activeStudyData: null,
  studyTab: "measurements",
  caseFilterGroup: "ALL",
  caseFilterOutcome: "ALL",
};

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function fmtDuration(ms) {
  if (ms == null || Number.isNaN(Number(ms))) return "—";
  const v = Number(ms);
  if (v < 1) return `${Math.round(v * 1000)} µs`;
  if (v >= 1000) return `${(v / 1000).toFixed(2)} s`;
  return v < 100 ? `${v.toFixed(2)} ms` : `${v.toFixed(1)} ms`;
}

function fmtTime(val) {
  if (!val) return "—";
  try {
    const d = typeof val === "number" ? new Date(val * 1000) : new Date(val);
    if (Number.isNaN(d.getTime())) return String(val);
    return d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit" });
  } catch {
    return String(val);
  }
}

function routePillClass(route) {
  if (route === "moc" || route === "hit") return "pill-anpm";
  if (route === "inkling" || route === "control") return "pill-neural";
  if (route === "hybrid") return "pill-purple";
  if (route === "error") return "pill-danger";
  return "pill-warn";
}

function toast(msg) {
  const host = $("#toast-region");
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  host.appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

async function apiGet(url) {
  const res = await fetch(url, { cache: "no-store" });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

async function apiPost(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {}),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

/* ===================== Theme Switcher ===================== */
function getThemeChoice() {
  try {
    const v = localStorage.getItem("anpm-color-scheme");
    return v === "light" || v === "dark" || v === "system" ? v : "dark";
  } catch {
    return "dark";
  }
}

function applyTheme(choice) {
  const scheme = choice === "system" ? "light dark" : choice;
  const meta = document.querySelector('meta[name="color-scheme"]');
  if (meta) {
    meta.content = scheme;
  }
  document.documentElement.style.colorScheme = scheme;
  try {
    localStorage.setItem("anpm-color-scheme", choice);
  } catch {}
  $$(".theme-btn").forEach((btn) => {
    btn.setAttribute("aria-pressed", String(btn.dataset.theme === choice));
  });
  if (state.page === "memory" && state.memory) {
    requestAnimationFrame(drawMemoryCanvas);
  }
}

function initTheme() {
  applyTheme(getThemeChoice());
  $$(".theme-btn").forEach((btn) => {
    btn.addEventListener("click", () => applyTheme(btn.dataset.theme));
  });
  window.addEventListener("storage", (e) => {
    if (e.key === "anpm-color-scheme") applyTheme(getThemeChoice());
  });
}

/* ===================== Health & Navigation ===================== */
async function refreshHealth() {
  try {
    const h = await apiGet("/api/health");
    $("#store-status-dot").className = "status-dot " + (h.ok ? "ok" : "err");
    $("#store-status-tag").textContent = h.native_owner ? "Live owner" : "Read-only";
    const ink = h.inkling || {};
    $("#inkling-status-dot").className = "status-dot " + (ink.reachable ? "ok" : "warn");
    $("#inkling-status-tag").textContent = ink.reachable ? "Online" : "Offline";
    if (h.store_path) {
      $("#topbar-store-pill").textContent = h.store_path.replace(/^\/home\/[^/]+/, "~");
      $("#topbar-store-pill").title = h.store_path;
    }
  } catch {
    $("#store-status-dot").className = "status-dot err";
    $("#store-status-tag").textContent = "Disconnected";
  }
}

function openPage(name) {
  state.page = name;
  const meta = PAGE_META[name] || PAGE_META.inference;
  $("#topbar-title").textContent = meta.title;
  $("#topbar-subtitle").textContent = meta.subtitle;

  $$(".nav-item").forEach((btn) => {
    if (btn.dataset.page === name) btn.setAttribute("aria-current", "page");
    else btn.removeAttribute("aria-current");
  });

  const panelTarget = (name === "benchmarks" || name === "experiments") ? "studies" : name;
  $$(".page").forEach((sec) => {
    sec.hidden = sec.dataset.pagePanel !== panelTarget;
  });
  const ws = $("#workspace");
  if (ws) { ws.scrollTop = 0; ws.scrollLeft = 0; }

  if (state.learningTimer && name !== "learning") {
    clearInterval(state.learningTimer);
    state.learningTimer = null;
  }

  if (state.memRafId && name !== "memory") {
    cancelAnimationFrame(state.memRafId);
    state.memRafId = null;
  }

  if (name === "memory") {
    if (!state.memory) loadMemory();
    else {
      requestAnimationFrame(() => {
        resizeMemoryCanvas();
        fitMemoryCamera();
        drawMemoryCanvas(performance.now());
        ensureMemoryAnimLoop();
      });
    }
  } else if (name === "pipeline") {
    if (!state.pipeline) loadPipeline();
  } else if (name === "learning") {
    loadLearning();
    syncLearningAutoRefresh();
  } else if (name === "training") {
    loadTraining();
  } else if (name === "benchmarks" || name === "experiments") {
    $("#studies-list-heading").textContent = name === "benchmarks" ? "Benchmarks" : "Experiments";
    state.studyTab = name === "benchmarks" ? "measurements" : "overview";
    syncStudySubtabs();
    if (!state.studiesMeta) loadStudies();
    else if (state.activeStudyData) renderStudyBody();
  }
}

/* ===================== 1. INFERENCE ===================== */
async function initInference() {
  try {
    const [ex, hist] = await Promise.all([apiGet("/api/examples"), apiGet("/api/history?limit=100")]);
    state.examples = ex.examples || [];
    if (ex.default_semantic_mode && $("#opt-semantic-mode")) {
      $("#opt-semantic-mode").value = ex.default_semantic_mode;
    }
    $("#conv-turn-badge").textContent = `T${ex.turn || 0}`;
    const chipBox = $("#example-chips");
    chipBox.innerHTML = "";
    state.examples.slice(0, 6).forEach((item) => {
      const b = document.createElement("button");
      b.type = "button";
      b.className = "chip";
      b.textContent = item.title;
      b.title = item.prompt;
      b.addEventListener("click", () => {
        $("#prompt-input").value = item.prompt;
        $("#prompt-input").focus();
      });
      chipBox.appendChild(b);
    });
    renderHistory(hist.runs || []);
    $("#badge-history").textContent = String(hist.total ?? (hist.runs || []).length);
    if ((hist.runs || []).length && !state.activeRun) {
      selectRun(hist.runs[0]);
    }
  } catch (err) {
    toast(`Could not load inference history: ${err.message}`);
  }
}

function renderHistory(runs) {
  state.history = runs;
  const q = ($("#history-search").value || "").trim().toLowerCase();
  const filtered = q
    ? runs.filter((r) =>
        (r.prompt || "").toLowerCase().includes(q) ||
        (r.display_route || "").toLowerCase().includes(q) ||
        (r.route || "").toLowerCase().includes(q))
    : runs;
  $("#history-count").textContent = String(filtered.length);
  const host = $("#history-list");
  if (!filtered.length) {
    host.innerHTML = `<p class="muted-note" style="padding:12px;">No matching runs.</p>`;
    return;
  }
  host.innerHTML = filtered
    .map((r, i) => {
      const active = state.activeRun && state.activeRun.id === r.id ? " active" : "";
      const routeCls = routePillClass(r.route);
      return `<button type="button" class="history-item${active}" data-run-idx="${i}">
        <span class="history-prompt">${esc(r.prompt || "(empty prompt)")}</span>
        <span class="history-meta">
          <span class="pill ${routeCls}">${esc(r.display_route || r.route || "run")}</span>
          <span class="mono">${esc(fmtDuration(r.elapsed_ms))}</span>
        </span>
      </button>`;
    })
    .join("");

  $$(".history-item", host).forEach((btn) => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.runIdx);
      if (filtered[idx]) selectRun(filtered[idx]);
    });
  });
}

function selectRun(run) {
  state.activeRun = run;
  $$(".history-item").forEach((el) => el.classList.remove("active"));
  const pills = [];
  if (run.route) {
    const icon = run.route === "moc" ? "◆" : run.route === "inkling" ? "●" : run.route === "error" ? "✕" : "◐";
    pills.push(`<span class="pill ${routePillClass(run.route)}">${icon} ${esc(run.display_route || run.route)}</span>`);
  }
  if (run.display_admission) {
    pills.push(`<span class="pill">${esc(run.display_admission)}</span>`);
  }
  if (run.skill) {
    pills.push(`<span class="pill pill-anpm">${esc(run.skill)}</span>`);
  }
  if (run.semantic && typeof run.semantic === "object") {
    const smMode = run.semantic.mode || "semantic";
    const smDec = String(run.semantic.decision || "").replace(/_/g, " ");
    pills.push(`<span class="pill pill-purple">◈ Semantic ${esc(smMode)} · ${esc(smDec)}</span>`);
  }
  $("#result-pills").innerHTML = pills.join("");
  $("#result-timing").textContent = run.elapsed_ms != null ? fmtDuration(run.elapsed_ms) : "";
  $("#result-answer").textContent = run.display_answer || run.answer || "No visible answer returned.";

  const banner = $("#result-learning-banner");
  if (run.display_learning) {
    banner.textContent = run.display_learning;
    banner.classList.remove("hidden");
  } else {
    banner.classList.add("hidden");
  }
  if ($("#scene-preview-box")) $("#scene-preview-box").classList.add("hidden");

  renderStages(run.stages || []);
  renderPathwayGraphSvg(run.graph, $("#inference-graph-wrap"));
  $("#inference-raw-json").textContent = JSON.stringify(run, null, 2);

  if (run.conversation_turn != null) {
    $("#conv-turn-badge").textContent = `T${run.conversation_turn}`;
  }
}

function renderSemanticStageBody(details) {
  if (!details || typeof details !== "object") return "";
  const rows = [];
  const mode = details.mode || "unknown";
  rows.push(["Semantic reader", mode === "shadow" ? "Shadow · comparison only" : "Assist · native C++"]);
  if (details.decision) rows.push(["Decision", String(details.decision).replace(/_/g, " ")]);
  if (details.reason) rows.push(["Reason", details.reason]);
  if (details.answer) rows.push([mode === "shadow" ? "Candidate answer" : "Semantic answer", details.answer]);

  const graph = details.graph || {};
  const mentions = graph.mentions || [];
  if (details.fast_path && mentions.length) {
    rows.push(["Verified reader evidence", mentions.map((f) => `${f.actor} · ${f.predicate} · ${f.scope} · ${f.basis}`).join("\n")]);
  } else if (mentions.length) {
    rows.push(["Source evidence (UTF-8 offsets)", mentions.map((n, i) =>
      `${i + 1}. ${n.text} · ${n.label} · ${n.begin}–${n.end} · ${((n.confidence || 0) * 100).toFixed(1)}%`).join("\n")]);
  }
  if (Array.isArray(graph.relations) && graph.relations.length) {
    rows.push(["Learned relationships", graph.relations.map((l) =>
      `${(l.from ?? 0) + 1} → ${(l.to ?? 0) + 1} · ${String(l.label || "").replace(/_/g, " ")} · ${((l.confidence || 0) * 100).toFixed(1)}%`).join("\n")]);
  }
  const plan = details.plan || {};
  if (Array.isArray(plan.steps) && plan.steps.length) {
    rows.push(["Plan steps", plan.steps.map((s, i) => `${i + 1}. ${String(s.name || "reader").replace(/_/g, " ")}: ${s.result ?? s.outcome ?? ""}`).join("\n")]);
  }
  if (Array.isArray(plan.reused) && plan.reused.length) rows.push(["Reused results", plan.reused.join(", ")]);
  if (Array.isArray(details.checks) && details.checks.length) rows.push(["Checks", details.checks.map((c) => String(c).replace(/_/g, " ")).join(" · ")]);
  if (details.selected && details.selected.contract_id) rows.push(["Selected pathway", details.selected.contract_id]);
  if (details.model_id) rows.push(["Model generation", details.model_id]);
  if (details.forwards != null || details.loads != null || details.elapsed_us != null) {
    const dur = details.elapsed_us != null ? fmtDuration(details.elapsed_us / 1000) : "—";
    rows.push(["Model work", `${details.forwards ?? 0} forwards · ${details.loads ?? 0} loads · ${dur}`]);
  }
  return `<div class="semantic-card">${rows.map(([k, v]) =>
    `<div class="semantic-row"><span class="semantic-row-k">${esc(k)}</span><pre class="kv-val mono">${esc(v)}</pre></div>`
  ).join("")}</div>`;
}

function renderStages(stages) {
  const host = $("#stage-timeline");
  if (!stages || !stages.length) {
    host.innerHTML = `<p class="muted-note">No pipeline stages recorded for this run.</p>`;
    return;
  }
  host.innerHTML = stages
    .map((st, idx) => {
      const dur = st.duration_us != null ? fmtDuration(st.duration_us / 1000) : (st.elapsed_ms != null ? fmtDuration(st.elapsed_ms) : "");
      const isSemantic = st.name === "semantic";
      const meta = isSemantic ? "" : (st.summary || st.reason || (st.details ? JSON.stringify(st.details).slice(0, 180) : ""));
      const extra = isSemantic ? renderSemanticStageBody(st.details) : "";
      return `<div class="stage-item">
        <div class="stage-index">${idx + 1}</div>
        <div>
          <div class="stage-title">${esc(st.display_label || st.label || st.name || "Stage")}</div>
          ${meta ? `<div class="stage-meta mono">${esc(meta)}</div>` : ""}
          ${extra}
        </div>
        <div class="stage-dur mono">${esc(dur)}</div>
      </div>`;
    })
    .join("");
}

function renderPathwayGraphSvg(graph, container) {
  if (!graph || !Array.isArray(graph.nodes) || !graph.nodes.length) {
    container.innerHTML = `<p class="muted-note">No composed pathway DAG attached to this record.</p>`;
    return;
  }
  const nodes = graph.nodes;
  const cols = Math.min(4, Math.max(2, Math.ceil(Math.sqrt(nodes.length))));
  const nodeW = 190;
  const nodeH = 56;
  const gapX = 58;
  const gapY = 48;
  const pad = 26;
  const positions = nodes.map((n, i) => {
    const col = i % cols;
    const row = Math.floor(i / cols);
    return {
      x: pad + col * (nodeW + gapX),
      y: pad + row * (nodeH + gapY),
      node: n,
      idx: i,
    };
  });
  const totalW = pad * 2 + cols * nodeW + (cols - 1) * gapX;
  const rows = Math.ceil(nodes.length / cols);
  const totalH = pad * 2 + rows * nodeH + (rows - 1) * gapY;

  let edgesSvg = "";
  positions.forEach((p) => {
    const inputs = p.node.inputs || [];
    inputs.forEach((srcIdx, k) => {
      const src = positions[srcIdx];
      if (!src) return;
      const x1 = src.x + nodeW / 2;
      const y1 = src.y + nodeH;
      const spread = inputs.length > 1 ? (k - (inputs.length - 1) / 2) * 28 : 0;
      const x2 = p.x + nodeW / 2 + spread;
      const y2 = p.y - 7; // Leave crisp synaptic cleft before postsynaptic receptor
      const cy = (y1 + y2) / 2;
      edgesSvg += `<g class="dag-synapse">
        <path d="M ${x1} ${y1} C ${x1} ${cy}, ${x2} ${cy}, ${x2} ${y2 - 3}" fill="none" stroke="var(--accent)" stroke-opacity="0.72" stroke-width="2.2" stroke-linecap="round"/>
        <circle cx="${x1}" cy="${y1}" r="3.2" fill="var(--accent)" fill-opacity="0.7"/>
        <circle cx="${x2}" cy="${y2 - 2}" r="4.2" fill="var(--accent-lime)" stroke="var(--surface)" stroke-width="1.2"/>
        <path d="M ${x2 - 6} ${p.y} Q ${x2} ${p.y - 4.5} ${x2 + 6} ${p.y}" fill="none" stroke="var(--accent)" stroke-width="2" stroke-linecap="round"/>
      </g>`;
    });
  });

  const nodesSvg = positions
    .map((p) => {
      const isOut = graph.output === p.idx;
      const val = p.node.value !== undefined ? ` = ${JSON.stringify(p.node.value)}` : "";
      const glow = isOut ? "var(--accent-soft)" : "var(--surface)";
      return `<g transform="translate(${p.x},${p.y})">
        <rect width="${nodeW}" height="${nodeH}" rx="12" fill="${glow}" stroke="${isOut ? "var(--accent)" : "var(--border-strong)"}" stroke-width="${isOut ? 2 : 1.3}"/>
        <circle cx="16" cy="20" r="5" fill="${isOut ? "var(--accent-lime)" : "var(--accent)"}" fill-opacity="0.88"/>
        <circle cx="16" cy="20" r="2" fill="var(--surface)"/>
        <text x="27" y="24" fill="var(--accent)" font-size="11" font-family="var(--font-mono)" font-weight="700">#${p.idx}${isOut ? " · OUTPUT SOMA" : " · DENDRITE"}</text>
        <text x="12" y="43" fill="var(--ink)" font-size="12.5" font-family="var(--font-sans)" font-weight="600">${esc((p.node.op || "op") + val).slice(0, 25)}</text>
      </g>`;
    })
    .join("");

  container.innerHTML = `<svg width="${totalW}" height="${totalH}" viewBox="0 0 ${totalW} ${totalH}" role="img" aria-label="Neural pathway DAG with synaptic junctions">
    ${edgesSvg}
    ${nodesSvg}
  </svg>`;
}

async function runSceneRender(prompt, mode = "hybrid") {
  const btn = $("#btn-render-scene");
  if (btn) btn.disabled = true;
  $("#ask-status-hint").textContent = "Rendering native C++ scene…";
  $("#result-pills").innerHTML = `<span class="pill pill-purple">◈ anpm-scene · ${esc(mode)}</span>`;
  $("#result-timing").textContent = "";
  $("#result-answer").textContent = `Rendering scene with native C++ anpm-scene (${mode})…`;
  $("#result-learning-banner").classList.add("hidden");
  $("#scene-preview-box").classList.add("hidden");
  try {
    let job = await apiPost("/api/scene/render", { prompt, mode });
    state.activeSceneJob = job.id;
    while (job.status === "running") {
      await new Promise((r) => setTimeout(r, 350));
      job = await apiGet(`/api/scene/status/${encodeURIComponent(job.id)}`);
      $("#result-timing").textContent = `${job.elapsed_s}s`;
    }
    if (job.status === "completed" && job.image_url) {
      $("#result-pills").innerHTML = `<span class="pill pill-anpm">◆ Scene rendered · ${esc(job.mode)}</span>` +
        (job.graph_id ? `<span class="pill mono">${esc(job.graph_id.slice(0, 12))}</span>` : "");
      $("#result-answer").textContent = prompt;
      $("#scene-preview-img").src = `${job.image_url}?t=${Date.now()}`;
      $("#scene-preview-meta").innerHTML = (job.details || []).slice(0, 6)
        .map((d) => `<div class="kv-block"><div class="kv-key">${esc(d.label)}</div><div class="kv-val mono">${esc(d.value)}</div></div>`)
        .join("");
      $("#scene-preview-box").classList.remove("hidden");
      $("#ask-status-hint").textContent = "Scene rendered";
      toast("Native C++ scene rendered");
    } else {
      $("#result-pills").innerHTML = `<span class="pill pill-danger">✕ Scene failed</span>`;
      $("#result-answer").textContent = job.log_tail || `anpm-scene exited with code ${job.returncode}`;
      $("#ask-status-hint").textContent = "Scene failed";
    }
  } catch (err) {
    $("#result-pills").innerHTML = `<span class="pill pill-danger">✕ Scene error</span>`;
    $("#result-answer").textContent = err.message;
    toast(`Scene render failed: ${err.message}`);
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function runAskStream(e) {
  e.preventDefault();
  const prompt = ($("#prompt-input").value || "").trim();
  if (!prompt) {
    toast("Enter a prompt first.");
    return;
  }
  // Auto-detect native scene render requests unless an image is attached
  if (!state.attachment) {
    try {
      const check = await apiPost("/api/scene/check", { prompt });
      if (check.scene_requested) {
        const mode = $("#opt-offline").checked ? "anpm-only" : "hybrid";
        await runSceneRender(prompt, mode);
        return;
      }
    } catch {}
  }

  const btn = $("#btn-ask");
  btn.disabled = true;
  $("#ask-status-hint").textContent = "Running…";
  $("#result-pills").innerHTML = `<span class="pill pill-anpm">● Executing</span>`;
  $("#result-timing").textContent = "";
  $("#result-answer").textContent = "Running C++20 ANPM composition…";
  $("#result-learning-banner").classList.add("hidden");
  $("#scene-preview-box").classList.add("hidden");
  state.liveStages = [];
  renderStages([]);

  try {
    const res = await fetch("/api/ask/stream", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        prompt,
        grounded: $("#opt-grounded").checked,
        offline: $("#opt-offline").checked,
        semantic_mode: $("#opt-semantic-mode") ? $("#opt-semantic-mode").value : "assist",
        attachment_id: state.attachment ? state.attachment.id : null,
        save: true,
      }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let eventType = "message";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const parts = buffer.split("\n\n");
      buffer = parts.pop() || "";
      for (const block of parts) {
        eventType = "message";
        const dataLines = [];
        for (const line of block.split("\n")) {
          if (line.startsWith("event:")) eventType = line.slice(6).trim();
          else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
        }
        if (!dataLines.length) continue;
        const payload = JSON.parse(dataLines.join("\n"));
        if (eventType === "stage") {
          state.liveStages.push(payload);
          renderStages(state.liveStages);
        } else if (eventType === "result") {
          selectRun(payload);
          const hist = await apiGet("/api/history?limit=100");
          renderHistory(hist.runs || []);
          $("#badge-history").textContent = String(hist.total ?? (hist.runs || []).length);
        } else if (eventType === "error") {
          throw new Error(payload.error || "Inference failed");
        }
      }
    }
    $("#ask-status-hint").textContent = "Complete";
  } catch (err) {
    $("#result-pills").innerHTML = `<span class="pill pill-danger">✕ Error</span>`;
    $("#result-answer").textContent = `Request failed: ${err.message}`;
    $("#ask-status-hint").textContent = "Failed";
    toast(err.message);
  } finally {
    btn.disabled = false;
  }
}

/* ===================== 2. MEMORY EXPLORER (3D/2D BIOLOGICAL NEURAL CORTEX) ===================== */
const DOMAIN_PALETTE = [
  "#34d399", "#60a5fa", "#fbbf24", "#c084fc", "#f472b6",
  "#2dd4bf", "#a3e635", "#fb923c", "#38bdf8", "#818cf8",
];

function domainColor(domain, domainsList) {
  const idx = domainsList.findIndex((d) => d.name === domain);
  return DOMAIN_PALETTE[(idx >= 0 ? idx : 0) % DOMAIN_PALETTE.length];
}

function hexToRgba(hex, alpha) {
  const clean = String(hex || "#34d399").replace("#", "");
  const r = parseInt(clean.slice(0, 2), 16) || 52;
  const g = parseInt(clean.slice(2, 4), 16) || 211;
  const b = parseInt(clean.slice(4, 6), 16) || 153;
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function seededRand(seedStr) {
  let h = 2166136261 >>> 0;
  for (let i = 0; i < seedStr.length; i++) {
    h ^= seedStr.charCodeAt(i);
    h = Math.imul(h, 16777619) >>> 0;
  }
  return () => {
    h = (Math.imul(h, 1664525) + 1013904223) >>> 0;
    return h / 4294967296;
  };
}

function generateDendriteTree2D(x, y, baseAngle, length, depth, maxDepth, rng, branches, spines) {
  const bend = (rng() - 0.5) * 0.52;
  const midAngle = baseAngle + bend * 0.6;
  const cx = x + Math.cos(midAngle) * length * 0.55;
  const cy = y + Math.sin(midAngle) * length * 0.55;
  const ex = x + Math.cos(baseAngle + bend) * length;
  const ey = y + Math.sin(baseAngle + bend) * length;
  branches.push({ x, y, cx, cy, ex, ey, depth });

  if (depth >= 1) {
    const spineCount = depth === 1 ? 2 : 1;
    for (let s = 0; s < spineCount; s++) {
      const t = 0.35 + rng() * 0.5;
      const omt = 1 - t;
      const px = omt * omt * x + 2 * omt * t * cx + t * t * ex;
      const py = omt * omt * y + 2 * omt * t * cy + t * t * ey;
      const side = rng() > 0.5 ? 1 : -1;
      const normal = baseAngle + bend + side * (Math.PI / 2);
      const sl = 2.4 + rng() * 1.8;
      spines.push({ x1: px, y1: py, x2: px + Math.cos(normal) * sl, y2: py + Math.sin(normal) * sl });
    }
  }

  if (depth < maxDepth) {
    const forks = depth === 0 ? 2 : (rng() > 0.38 ? 2 : 1);
    for (let f = 0; f < forks; f++) {
      const spread = forks === 2 ? (f === 0 ? -1 : 1) * (0.34 + rng() * 0.34) : (rng() - 0.5) * 0.5;
      generateDendriteTree2D(ex, ey, baseAngle + bend + spread, length * (0.62 + rng() * 0.14), depth + 1, maxDepth, rng, branches, spines);
    }
  }
}

function generateDendriteTree3D(x, y, z, dx, dy, dz, length, depth, maxDepth, rng, branches) {
  // Normalize direction
  const mag = Math.hypot(dx, dy, dz) || 1;
  const ux = dx / mag;
  const uy = dy / mag;
  const uz = dz / mag;
  const jx = (rng() - 0.5) * 0.45;
  const jy = (rng() - 0.5) * 0.45;
  const jz = (rng() - 0.5) * 0.45;
  const cx = x + (ux + jx * 0.5) * length * 0.55;
  const cy = y + (uy + jy * 0.5) * length * 0.55;
  const cz = z + (uz + jz * 0.5) * length * 0.55;
  const ex = x + (ux + jx) * length;
  const ey = y + (uy + jy) * length;
  const ez = z + (uz + jz) * length;
  branches.push({ x, y, z, cx, cy, cz, ex, ey, ez, depth });

  if (depth < maxDepth) {
    const forks = depth === 0 ? 2 : (rng() > 0.45 ? 2 : 1);
    for (let f = 0; f < forks; f++) {
      const s = f === 0 ? 1 : -1;
      const ndx = ux + jx + s * (0.35 + rng() * 0.35) * (uy || 0.6);
      const ndy = uy + jy - s * (0.35 + rng() * 0.35) * (ux || 0.6);
      const ndz = uz + jz + (rng() - 0.5) * 0.65;
      generateDendriteTree3D(ex, ey, ez, ndx, ndy, ndz, length * 0.65, depth + 1, maxDepth, rng, branches);
    }
  }
}

function generateNeuronAnatomy(rec, x2, y2, x3, y3, z3, color, synapseDegree) {
  const rng = seededRand(rec.key || rec.title || "anpm");
  const morphology = rec.has_graph ? "Pyramidal" : rec.has_scene ? "Stellate" : "Multipolar";
  const r = Math.min(13, (rec.has_graph ? 9.2 : rec.has_scene ? 9.6 : 7.6) + Math.min(3.2, synapseDegree * 0.55));

  const lobes = morphology === "Pyramidal" ? 5 : morphology === "Stellate" ? 7 : 6;
  const baseRot = rng() * Math.PI * 2;
  const somaPts = [];
  for (let i = 0; i < lobes * 2; i++) {
    const ang = baseRot + (i / (lobes * 2)) * Math.PI * 2;
    const isPeak = i % 2 === 0;
    let rad = isPeak ? r * (1.06 + rng() * 0.18) : r * (0.68 + rng() * 0.12);
    if (morphology === "Pyramidal" && i === 0) rad = r * 1.48;
    somaPts.push({ x: Math.cos(ang) * rad, y: Math.sin(ang) * rad, ang, isPeak });
  }

  // 2D dendritic arbors
  const branches2d = [];
  const spines2d = [];
  const trunkCount = morphology === "Pyramidal" ? 5 : morphology === "Stellate" ? 6 : 4;
  const maxDepth = rec.has_graph || rec.has_scene || synapseDegree > 0 ? 2 : 1;
  for (let i = 0; i < trunkCount; i++) {
    const pt = somaPts[(i * 2) % somaPts.length];
    const isApical = morphology === "Pyramidal" && i === 0;
    const len = (isApical ? 22 : 13) + rng() * 8 + Math.min(6, (rec.node_count || 0) * 1.1);
    generateDendriteTree2D(x2 + pt.x * 0.88, y2 + pt.y * 0.88, pt.ang + (rng() - 0.5) * 0.22, len, 0, maxDepth, rng, branches2d, spines2d);
  }

  // 3D dendritic arbors extending genuinely in 3D space
  const branches3d = [];
  for (let i = 0; i < trunkCount; i++) {
    const theta = rng() * Math.PI * 2;
    const phi = Math.acos(2 * rng() - 1);
    const dx = Math.sin(phi) * Math.cos(theta);
    const dy = Math.sin(phi) * Math.sin(theta);
    const dz = Math.cos(phi);
    const len = (i === 0 && morphology === "Pyramidal" ? 26 : 16) + rng() * 9;
    generateDendriteTree3D(x3 + dx * r * 0.85, y3 + dy * r * 0.85, z3 + dz * r * 0.85, dx, dy, dz, len, 0, maxDepth, rng, branches3d);
  }

  return {
    rec,
    x2,
    y2,
    x3,
    y3,
    z3,
    r,
    color,
    morphology,
    synapseDegree,
    somaPts,
    branches2d,
    spines2d,
    branches3d,
    screen: { sx: 0, sy: 0, scale: 1, depth: 0, visible: true },
  };
}

function setMemoryCanvasEmpty(msg) {
  const box = $("#memory-canvas-empty");
  if (!box) return;
  if (msg) {
    $("#memory-canvas-empty-msg").textContent = msg;
    box.classList.remove("hidden");
  } else {
    box.classList.add("hidden");
  }
}

async function loadMemory(source) {
  setMemoryCanvasEmpty("Loading neural pathways…");
  try {
    const qs = source ? `?source=${encodeURIComponent(source)}` : "";
    const data = await apiGet(`/api/memory${qs}`);
    state.memory = data;
    $("#badge-memory").textContent = String(data.total || 0);

    const sel = $("#memory-source");
    if (!sel.options.length || sel.value !== data.source) {
      sel.innerHTML = (data.sources || []).map((s) => `<option value="${esc(s)}"${s === data.source ? " selected" : ""}>${esc(s)}</option>`).join("");
    }

    const fp = data.footprint || {};
    $("#kpi-mem-count").textContent = String(data.total ?? 0);
    $("#kpi-mem-pending").textContent = fp.pending_records != null ? `${fp.pending_records} pending flush` : data.note;
    $("#kpi-mem-ram").textContent = fp.resident_bytes_label || "—";
    $("#kpi-mem-budget").textContent = fp.budget_bytes_label ? `Budget: ${fp.budget_bytes_label}` : "Archived snapshot";
    const pct = fp.budget_bytes ? Math.min(100, Math.round((100 * (fp.resident_bytes || 0)) / fp.budget_bytes)) : 0;
    $("#kpi-mem-bar").style.width = `${pct}%`;
    $("#kpi-mem-disk").textContent = fp.checkpoint_bytes_label || "—";
    $("#kpi-mem-scenes").textContent = fp.scene_checkpoint_files != null ? `${fp.scene_checkpoint_files} scene checkpoints` : "—";
    $("#kpi-mem-graph").textContent = fp.graph_nodes != null ? `${fp.graph_nodes}N / ${fp.graph_edges || 0}E` : `${data.records.filter((r) => r.has_graph).length} graphs`;
    $("#kpi-mem-links").textContent = `${(data.links || []).length} synaptic links`;

    const chips = $("#memory-domain-chips");
    chips.innerHTML = [`<button type="button" class="chip${state.memoryDomain === "ALL" ? " active" : ""}" data-domain="ALL">All (${data.total})</button>`]
      .concat((data.domains || []).map((d) => {
        const c = domainColor(d.name, data.domains);
        const act = state.memoryDomain === d.name ? " active" : "";
        return `<button type="button" class="chip${act}" data-domain="${esc(d.name)}"><span class="dot" style="background:${c};margin-inline-end:5px;"></span>${esc(d.name)} (${d.count})</button>`;
      }))
      .join("");

    $$("[data-domain]", chips).forEach((btn) => {
      btn.addEventListener("click", () => {
        state.memoryDomain = btn.dataset.domain;
        $$("[data-domain]", chips).forEach((b) => b.classList.toggle("active", b === btn));
        renderMemoryViews();
      });
    });

    buildConstellationLayout();
    setMemoryCanvasEmpty(data.records.length ? null : "No pathways in this memory source.");
    renderMemoryViews();
    if (!state.selectedRecordKey && data.records.length) {
      inspectMemoryRecord(data.records[0].key, { triggerPulse: false });
    }
  } catch (err) {
    setMemoryCanvasEmpty(`Could not reach ANPM backend (${err.message}).`);
    toast(`Memory load failed: ${err.message}`);
  }
}

function filteredMemoryRecords() {
  if (!state.memory) return [];
  const q = state.memorySearch.trim().toLowerCase();
  return state.memory.records.filter((r) => {
    if (state.memoryDomain !== "ALL" && r.domain !== state.memoryDomain) return false;
    if (!q) return true;
    return (
      (r.title || "").toLowerCase().includes(q) ||
      (r.domain || "").toLowerCase().includes(q) ||
      (r.operation || "").toLowerCase().includes(q) ||
      (r.key || "").toLowerCase().includes(q)
    );
  });
}

function buildConstellationLayout() {
  const data = state.memory;
  if (!data) return;
  const domains = data.domains || [];
  const degree = new Map();
  for (const lk of (data.links || [])) {
    degree.set(lk.parent, (degree.get(lk.parent) || 0) + 1);
    degree.set(lk.target, (degree.get(lk.target) || 0) + 1);
  }

  const grouped = new Map();
  for (const r of data.records) {
    if (!grouped.has(r.domain)) grouped.set(r.domain, []);
    grouped.get(r.domain).push(r);
  }

  const nodes = [];
  const domainFibers = [];
  const clusterCount = Math.max(1, grouped.size);
  const golden = Math.PI * (3 - Math.sqrt(5));
  let cIdx = 0;

  for (const [domain, list] of grouped.entries()) {
    // 2D cluster center
    const angle2d = (cIdx / clusterCount) * Math.PI * 2 - Math.PI / 2;
    const clusterR2d = clusterCount === 1 ? 0 : 285;
    const cx2 = Math.cos(angle2d) * clusterR2d;
    const cy2 = Math.sin(angle2d) * clusterR2d;

    // 3D cortical lobe center on a brain-like ellipsoid manifold
    const yNorm = clusterCount === 1 ? 0 : 1 - (cIdx / Math.max(1, clusterCount - 1)) * 2;
    const radAtY = Math.sqrt(Math.max(0, 1 - yNorm * yNorm));
    const theta3d = golden * cIdx;
    const lobeX = Math.cos(theta3d) * radAtY * 260;
    const lobeY = yNorm * 195;
    const lobeZ = Math.sin(theta3d) * radAtY * 235;

    const color = domainColor(domain, domains);
    const clusterNodes = [];
    list.forEach((rec, i) => {
      // 2D position
      const a = i * 2.399963229728653;
      const rad2 = i === 0 ? 0 : 28 + Math.sqrt(i) * 32;
      const nx2 = cx2 + Math.cos(a) * rad2;
      const ny2 = cy2 + Math.sin(a) * rad2;

      // 3D local cortical column spread around the lobe center
      const rng = seededRand((rec.key || "") + "pos3d");
      const subR = i === 0 ? 0 : 24 + Math.cbrt(i) * 38;
      const t3 = rng() * Math.PI * 2;
      const p3 = Math.acos(2 * rng() - 1);
      // Higher-synapse hub pathways sit slightly deeper (inner white-matter/subcortical routing)
      const deg = degree.get(rec.key) || 0;
      const depthPull = deg >= 3 ? 0.72 : 1.0;
      const nx3 = lobeX * depthPull + Math.sin(p3) * Math.cos(t3) * subR;
      const ny3 = lobeY * depthPull + Math.sin(p3) * Math.sin(t3) * subR;
      const nz3 = lobeZ * depthPull + Math.cos(p3) * subR;

      const neuron = generateNeuronAnatomy(rec, nx2, ny2, nx3, ny3, nz3, color, deg);
      nodes.push(neuron);
      clusterNodes.push(neuron);
    });

    for (let i = 1; i < clusterNodes.length; i++) {
      const cur = clusterNodes[i];
      let nearest = clusterNodes[0];
      let bestD = Infinity;
      for (let j = 0; j < i; j++) {
        const d = Math.hypot(clusterNodes[j].x3 - cur.x3, clusterNodes[j].y3 - cur.y3, clusterNodes[j].z3 - cur.z3);
        if (d < bestD) { bestD = d; nearest = clusterNodes[j]; }
      }
      if (bestD < 155) {
        domainFibers.push({ a: nearest, b: cur, color });
      }
    }
    cIdx++;
  }

  // Precompute verified axons & synaptic cleft geometry in BOTH 2D and 3D
  const nodeByKey = new Map(nodes.map((n) => [n.rec.key, n]));
  const synapses = [];
  for (const lk of (data.links || [])) {
    const a = nodeByKey.get(lk.parent);
    const b = nodeByKey.get(lk.target);
    if (!a || !b || a === b) continue;
    const rng = seededRand(lk.parent + lk.target + (lk.role || ""));
    const sign = rng() > 0.5 ? 1 : -1;

    // 2D Bezier control & cleft
    const dx2 = b.x2 - a.x2;
    const dy2 = b.y2 - a.y2;
    const dist2 = Math.hypot(dx2, dy2) || 1;
    const bow2 = sign * Math.min(64, dist2 * (0.14 + rng() * 0.14));
    const cx2 = (a.x2 + b.x2) / 2 - (dy2 / dist2) * bow2;
    const cy2 = (a.y2 + b.y2) / 2 + (dx2 / dist2) * bow2;
    const arrDx2 = b.x2 - cx2;
    const arrDy2 = b.y2 - cy2;
    const arrLen2 = Math.hypot(arrDx2, arrDy2) || 1;
    const postX2 = b.x2 - (arrDx2 / arrLen2) * (b.r + 12);
    const postY2 = b.y2 - (arrDy2 / arrLen2) * (b.r + 12);
    const preX2 = postX2 - (arrDx2 / arrLen2) * 4.2;
    const preY2 = postY2 - (arrDy2 / arrLen2) * 4.2;

    // 3D Bezier control (curved white-matter commissural tract arcing softly inward/outward)
    const mx3 = (a.x3 + b.x3) / 2;
    const my3 = (a.y3 + b.y3) / 2;
    const mz3 = (a.z3 + b.z3) / 2;
    const pull = 0.72 + rng() * 0.22; // gentle arc toward subcortical white matter
    const cx3 = mx3 * pull + (rng() - 0.5) * 32;
    const cy3 = my3 * pull + (rng() - 0.5) * 32;
    const cz3 = mz3 * pull + (rng() - 0.5) * 32;

    const adx3 = b.x3 - cx3;
    const ady3 = b.y3 - cy3;
    const adz3 = b.z3 - cz3;
    const alen3 = Math.hypot(adx3, ady3, adz3) || 1;
    const postX3 = b.x3 - (adx3 / alen3) * (b.r + 13);
    const postY3 = b.y3 - (ady3 / alen3) * (b.r + 13);
    const postZ3 = b.z3 - (adz3 / alen3) * (b.r + 13);
    const preX3 = postX3 - (adx3 / alen3) * 4.6;
    const preY3 = postY3 - (ady3 / alen3) * 4.6;
    const preZ3 = postZ3 - (adz3 / alen3) * 4.6;

    synapses.push({
      link: lk,
      a,
      b,
      // 2D
      startX2: a.x2 + (dx2 / dist2) * (a.r * 0.9),
      startY2: a.y2 + (dy2 / dist2) * (a.r * 0.9),
      cx2, cy2, preX2, preY2, postX2, postY2,
      // 3D
      startX3: a.x3, startY3: a.y3, startZ3: a.z3,
      cx3, cy3, cz3, preX3, preY3, preZ3, postX3, postY3, postZ3,
      screenCleft: { sx: 0, sy: 0, visible: true },
    });
  }

  state.memNodes = nodes;
  state.memSynapses = synapses;
  state.memDomainFibers = domainFibers;
  if ($("#memory-synapse-count")) {
    $("#memory-synapse-count").textContent = `${synapses.length} synapses`;
  }
  fitMemoryCamera();
}

function fitMemoryCamera() {
  const canvas = $("#memory-canvas");
  let zoom = state.cortexDim === "3d" ? 0.78 : 0.58;
  if (canvas && canvas.parentElement && state.memNodes.length) {
    const rect = canvas.parentElement.getBoundingClientRect();
    if (rect.width > 40 && rect.height > 40) {
      if (state.cortexDim === "3d") {
        let maxR = 1;
        for (const n of state.memNodes) {
          maxR = Math.max(maxR, Math.hypot(n.x3, n.y3, n.z3) + n.r + 36);
        }
        zoom = Math.max(0.32, Math.min(1.45, (Math.min(rect.width, rect.height) * 0.44) / maxR));
      } else {
        let maxX = 1;
        let maxY = 1;
        for (const n of state.memNodes) {
          maxX = Math.max(maxX, Math.abs(n.x2) + n.r + 36);
          maxY = Math.max(maxY, Math.abs(n.y2) + n.r + 36);
        }
        zoom = Math.max(0.24, Math.min(1.05, Math.min((rect.width * 0.45) / maxX, (rect.height * 0.43) / maxY)));
      }
    }
  }
  state.memCam = {
    panX: 0,
    panY: 0,
    zoom,
    yaw: state.memCam.yaw ?? 0.42,
    pitch: state.memCam.pitch ?? 0.28,
    dragging: false,
    dragMode: "orbit",
    lx: 0,
    ly: 0,
    moved: false,
  };
}

function resizeMemoryCanvas() {
  const canvas = $("#memory-canvas");
  if (!canvas || !canvas.parentElement) return false;
  const rect = canvas.parentElement.getBoundingClientRect();
  if (rect.width < 2 || rect.height < 2) return false;
  const dpr = window.devicePixelRatio || 1;
  const targetW = Math.floor(rect.width * dpr);
  const targetH = Math.floor(rect.height * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  return true;
}

function project3D(x, y, z, w, h, cam, cosY, sinY, cosP, sinP) {
  const rx = x * cosY + z * sinY;
  const rz1 = -x * sinY + z * cosY;
  const ry = y * cosP - rz1 * sinP;
  const rz = y * sinP + rz1 * cosP;
  const fov = 920;
  const denom = fov + rz;
  if (denom < 70) return { sx: 0, sy: 0, scale: 0, depth: rz, visible: false };
  const p = (fov / denom) * cam.zoom;
  return {
    sx: w / 2 + cam.panX + rx * p,
    sy: h / 2 + cam.panY + ry * p,
    scale: p,
    depth: rz,
    visible: true,
  };
}

function project2D(x, y, w, h, cam) {
  return {
    sx: w / 2 + cam.panX + x * cam.zoom,
    sy: h / 2 + cam.panY + y * cam.zoom,
    scale: cam.zoom,
    depth: 0,
    visible: true,
  };
}

function quadPt2D(x0, y0, cx, cy, x1, y1, t) {
  const omt = 1 - t;
  return {
    x: omt * omt * x0 + 2 * omt * t * cx + t * t * x1,
    y: omt * omt * y0 + 2 * omt * t * cy + t * t * y1,
  };
}

function drawSomaBodyScreen(ctx, n, sx, sy, sc, isSelected, isHovered, depol) {
  const pts = n.somaPts;
  if (!pts.length || sc <= 0.05) return;
  const boost = isSelected ? 1.24 : isHovered ? 1.15 : 1 + depol * 0.25;
  const r = n.r * sc * boost;

  ctx.save();
  ctx.translate(sx, sy);

  // Soft bioluminescent membrane aura (intensifies dramatically when triggered/depolarized)
  const auraR = r * (isSelected ? 2.7 : depol > 0.05 ? 2.2 + depol * 1.4 : isHovered ? 2.1 : 1.5);
  const aura = ctx.createRadialGradient(0, 0, r * 0.2, 0, 0, auraR);
  aura.addColorStop(0, depol > 0.15 ? `rgba(190, 242, 100, ${0.42 + depol * 0.45})` : hexToRgba(n.color, isSelected ? 0.52 : isHovered ? 0.38 : 0.22));
  aura.addColorStop(1, hexToRgba(n.color, 0));
  ctx.fillStyle = aura;
  ctx.beginPath();
  ctx.arc(0, 0, auraR, 0, Math.PI * 2);
  ctx.fill();

  // Expanding depolarization shockwave ring when freshly triggered
  if (depol > 0.05) {
    ctx.beginPath();
    ctx.arc(0, 0, r * (1.2 + (1 - depol) * 2.4), 0, Math.PI * 2);
    ctx.strokeStyle = `rgba(190, 242, 100, ${depol * 0.85})`;
    ctx.lineWidth = 1.8 * Math.max(0.7, sc);
    ctx.stroke();
  }

  // Sculpted organic soma contour
  ctx.scale(sc * boost, sc * boost);
  ctx.beginPath();
  const len = pts.length;
  for (let i = 0; i < len; i++) {
    const p0 = pts[i];
    const p1 = pts[(i + 1) % len];
    const mx = (p0.x + p1.x) / 2;
    const my = (p0.y + p1.y) / 2;
    if (i === 0) {
      const prev = pts[len - 1];
      ctx.moveTo((prev.x + p0.x) / 2, (prev.y + p0.y) / 2);
    }
    ctx.quadraticCurveTo(p0.x, p0.y, mx, my);
  }
  ctx.closePath();

  const bodyGrad = ctx.createRadialGradient(-n.r * 0.2, -n.r * 0.2, 1, 0, 0, n.r * 1.35);
  bodyGrad.addColorStop(0, depol > 0.2 ? "#ffffff" : "#ecfccb");
  bodyGrad.addColorStop(0.45, depol > 0.35 ? "#bef264" : n.color);
  bodyGrad.addColorStop(1, hexToRgba(n.color, 0.5));
  ctx.fillStyle = bodyGrad;
  ctx.fill();
  ctx.strokeStyle = isSelected || depol > 0.2 ? "#ffffff" : hexToRgba(n.color, 0.92);
  ctx.lineWidth = isSelected ? 1.8 : 0.95;
  ctx.stroke();

  // Luminous nucleus & nucleolus
  ctx.beginPath();
  ctx.arc(0, 0, n.r * 0.38, 0, Math.PI * 2);
  ctx.fillStyle = "rgba(240, 253, 244, 0.92)";
  ctx.fill();
  ctx.beginPath();
  ctx.arc(0, 0, n.r * 0.14, 0, Math.PI * 2);
  ctx.fillStyle = "rgba(6, 24, 18, 0.85)";
  ctx.fill();

  ctx.restore();
}

function draw3DCortexGuides(ctx, w, h, cam, cosY, sinY, cosP, sinP, isLight) {
  const stroke = isLight ? "rgba(16, 33, 27, 0.08)" : "rgba(147, 171, 163, 0.10)";
  ctx.strokeStyle = stroke;
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 7]);
  const rings = [
    { rx: 315, ry: 0, rz: 285, axis: "y" },
    { rx: 315, ry: 235, rz: 0, axis: "z" },
    { rx: 0, ry: 235, rz: 285, axis: "x" },
  ];
  for (const ring of rings) {
    ctx.beginPath();
    let started = false;
    for (let i = 0; i <= 48; i++) {
      const a = (i / 48) * Math.PI * 2;
      const x = ring.axis === "x" ? 0 : Math.cos(a) * ring.rx;
      const y = ring.axis === "y" ? 0 : (ring.axis === "z" ? Math.sin(a) * ring.ry : Math.cos(a) * ring.ry);
      const z = ring.axis === "z" ? 0 : Math.sin(a) * ring.rz;
      const pt = project3D(x, y, z, w, h, cam, cosY, sinY, cosP, sinP);
      if (!pt.visible) { started = false; continue; }
      if (!started) { ctx.moveTo(pt.sx, pt.sy); started = true; }
      else ctx.lineTo(pt.sx, pt.sy);
    }
    ctx.stroke();
  }
  ctx.setLineDash([]);
}

function drawMemoryCanvas(now = performance.now()) {
  const canvas = $("#memory-canvas");
  if (!canvas || canvas.offsetParent === null) return;
  if (!resizeMemoryCanvas()) return;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const w = canvas.width / dpr;
  const h = canvas.height / dpr;
  const is3D = state.cortexDim === "3d";
  const isLight = getComputedStyle(document.documentElement).colorScheme === "light";
  const cam = state.memCam;
  const cosY = Math.cos(cam.yaw);
  const sinY = Math.sin(cam.yaw);
  const cosP = Math.cos(cam.pitch);
  const sinP = Math.sin(cam.pitch);
  const proj = (x, y, z = 0) => (is3D ? project3D(x, y, z, w, h, cam, cosY, sinY, cosP, sinP) : project2D(x, y, w, h, cam));

  // Prune expired depolarizations
  for (const [k, info] of state.memDepolarized.entries()) {
    if (now >= info.until) state.memDepolarized.delete(k);
  }
  const getDepol = (key) => {
    const info = state.memDepolarized.get(key);
    if (!info) return 0;
    return Math.max(0, Math.min(1, (info.until - now) / info.duration));
  };

  ctx.save();
  ctx.scale(dpr, dpr);
  ctx.clearRect(0, 0, w, h);

  const visibleKeys = new Set(filteredMemoryRecords().map((r) => r.key));
  const focusKey = state.memHoveredNode?.rec?.key || state.selectedRecordKey;
  const connectedToFocus = new Set();
  if (focusKey) {
    connectedToFocus.add(focusKey);
    for (const s of state.memSynapses) {
      if (s.a.rec.key === focusKey) connectedToFocus.add(s.b.rec.key);
      if (s.b.rec.key === focusKey) connectedToFocus.add(s.a.rec.key);
    }
  }

  // Project all nodes first
  for (const n of state.memNodes) {
    n.screen = is3D ? proj(n.x3, n.y3, n.z3) : proj(n.x2, n.y2, 0);
  }

  // Guide rings
  if (is3D) {
    draw3DCortexGuides(ctx, w, h, cam, cosY, sinY, cosP, sinP, isLight);
  } else {
    ctx.strokeStyle = isLight ? "rgba(16, 33, 27, 0.08)" : "rgba(147, 171, 163, 0.10)";
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 7]);
    for (const r of [140, 285, 445]) {
      ctx.beginPath();
      ctx.arc(w / 2 + cam.panX, h / 2 + cam.panY, r * cam.zoom, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.setLineDash([]);
  }

  // 1. Ambient cortical domain fibers (calm resting background structure)
  if (!state.memSynapsesOnly) {
    for (const f of state.memDomainFibers) {
      if (!f.a.screen.visible || !f.b.screen.visible) continue;
      const vis = visibleKeys.has(f.a.rec.key) && visibleKeys.has(f.b.rec.key);
      const depthFade = is3D ? Math.max(0.25, Math.min(1, (f.a.screen.scale + f.b.screen.scale) * 0.55)) : 1;
      ctx.strokeStyle = hexToRgba(f.color, (vis ? (isLight ? 0.16 : 0.12) : 0.03) * depthFade);
      ctx.lineWidth = 0.85;
      ctx.beginPath();
      ctx.moveTo(f.a.screen.sx, f.a.screen.sy);
      ctx.lineTo(f.b.screen.sx, f.b.screen.sy);
      ctx.stroke();
    }
  }

  // Collect currently firing pulses per synapse (ONLY active when actually triggered!)
  const pulsesBySynapse = new Map();
  const alivePulses = [];
  for (const p of state.memActivePulses) {
    if (now < p.start) {
      alivePulses.push(p);
      continue;
    }
    const progress = (now - p.start) / p.duration;
    if (progress >= 1) {
      // Trigger arrival depolarization on postsynaptic neuron!
      const targetKey = p.reverse ? p.synapse.a.rec.key : p.synapse.b.rec.key;
      state.memDepolarized.set(targetKey, { until: now + 1100, duration: 1100 });
      continue;
    }
    alivePulses.push(p);
    if (!pulsesBySynapse.has(p.synapse)) pulsesBySynapse.set(p.synapse, []);
    pulsesBySynapse.get(p.synapse).push({ progress, reverse: p.reverse });
  }
  state.memActivePulses = alivePulses;

  // 2. Verified Axons + Myelin Sheaths + Synaptic Boutons & Clefts (depth-sorted in 3D)
  const sortedSynapses = state.memSynapses.slice();
  if (is3D) {
    sortedSynapses.sort((u, v) => (v.a.screen.depth + v.b.screen.depth) - (u.a.screen.depth + u.b.screen.depth));
  }

  for (const s of sortedSynapses) {
    const pStart = is3D ? proj(s.startX3, s.startY3, s.startZ3) : proj(s.startX2, s.startY2, 0);
    const pCtrl = is3D ? proj(s.cx3, s.cy3, s.cz3) : proj(s.cx2, s.cy2, 0);
    const pPre = is3D ? proj(s.preX3, s.preY3, s.preZ3) : proj(s.preX2, s.preY2, 0);
    const pPost = is3D ? proj(s.postX3, s.postY3, s.postZ3) : proj(s.postX2, s.postY2, 0);
    const pTarget = s.b.screen;
    if (!pStart.visible || !pPre.visible || !pPost.visible || !pTarget.visible) {
      s.screenCleft = { sx: -9999, sy: -9999, visible: false };
      continue;
    }

    const cleftSx = (pPre.sx + pPost.sx) / 2;
    const cleftSy = (pPre.sy + pPost.sy) / 2;
    s.screenCleft = { sx: cleftSx, sy: cleftSy, visible: true };

    const bothVis = visibleKeys.has(s.a.rec.key) && visibleKeys.has(s.b.rec.key);
    const activePulses = pulsesBySynapse.get(s) || [];
    const isFiring = activePulses.length > 0;
    const isHot = isFiring || state.memHoveredSynapse === s || (focusKey && (s.a.rec.key === focusKey || s.b.rec.key === focusKey));
    const depthFade = is3D ? Math.max(0.28, Math.min(1, pPre.scale * 1.05)) : 1;
    const alpha = (!bothVis ? 0.05 : isHot ? 0.94 : 0.34) * depthFade;

    // Curved axon fiber
    ctx.strokeStyle = isHot ? "#bef264" : hexToRgba(s.a.color, alpha);
    ctx.lineWidth = (isHot ? 2.1 : 1.1) * Math.max(0.5, Math.min(1.5, pPre.scale));
    ctx.beginPath();
    ctx.moveTo(pStart.sx, pStart.sy);
    ctx.quadraticCurveTo(pCtrl.sx, pCtrl.sy, pPre.sx, pPre.sy);
    ctx.stroke();

    // Subtle myelin sheath beads when highlighted or close
    if (bothVis && (isHot || pPre.scale >= 0.8)) {
      ctx.strokeStyle = isLight ? `rgba(4, 120, 87, ${alpha * 0.32})` : `rgba(209, 250, 229, ${alpha * 0.25})`;
      ctx.lineWidth = (isHot ? 4.2 : 2.8) * Math.max(0.55, Math.min(1.3, pPre.scale));
      ctx.lineCap = "round";
      for (const seg of [0.22, 0.45, 0.68]) {
        const q1 = quadPt2D(pStart.sx, pStart.sy, pCtrl.sx, pCtrl.sy, pPre.sx, pPre.sy, seg);
        const q2 = quadPt2D(pStart.sx, pStart.sy, pCtrl.sx, pCtrl.sy, pPre.sx, pPre.sy, seg + 0.1);
        ctx.beginPath();
        ctx.moveTo(q1.x, q1.y);
        ctx.lineTo(q2.x, q2.y);
        ctx.stroke();
      }
    }

    // Postsynaptic dendrite stem
    ctx.strokeStyle = hexToRgba(s.b.color, (bothVis ? (isHot ? 0.88 : 0.38) : 0.05) * depthFade);
    ctx.lineWidth = 1.2 * Math.max(0.5, Math.min(1.4, pPost.scale));
    ctx.beginPath();
    ctx.moveTo(pPost.sx, pPost.sy);
    ctx.lineTo(pTarget.sx, pTarget.sy);
    ctx.stroke();

    // Presynaptic Bouton + Synaptic Cleft + Postsynaptic Receptor Cup
    if (bothVis) {
      const ang = Math.atan2(pPost.sy - pPre.sy, pPost.sx - pPre.sx);
      const sc = Math.max(0.45, Math.min(1.8, pPre.scale));

      // Presynaptic bouton
      ctx.save();
      ctx.translate(pPre.sx, pPre.sy);
      ctx.rotate(ang);
      ctx.beginPath();
      ctx.ellipse(-1.4 * sc, 0, (isHot ? 3.9 : 2.8) * sc, (isHot ? 3.0 : 2.1) * sc, 0, 0, Math.PI * 2);
      ctx.fillStyle = isHot ? "#bef264" : hexToRgba(s.a.color, 0.82 * depthFade);
      ctx.fill();
      ctx.restore();

      // Synaptic cleft glow (subtle at rest, vivid flash ONLY when firing or hovered/selected!)
      let arrivalFlash = 0;
      for (const ap of activePulses) {
        if (ap.progress > 0.78) arrivalFlash = Math.max(arrivalFlash, (ap.progress - 0.78) / 0.22);
      }
      if (isHot || arrivalFlash > 0 || sc >= 0.75) {
        const glowR = ((isHot ? 7.2 : 4.2) + arrivalFlash * 7.5) * sc;
        const cleftGrad = ctx.createRadialGradient(cleftSx, cleftSy, 0.4, cleftSx, cleftSy, glowR);
        cleftGrad.addColorStop(0, `rgba(236, 252, 203, ${(isHot ? 0.85 : 0.32) + arrivalFlash * 0.45})`);
        cleftGrad.addColorStop(0.5, `rgba(52, 211, 153, ${(isHot ? 0.42 : 0.14) + arrivalFlash * 0.35})`);
        cleftGrad.addColorStop(1, "rgba(52, 211, 153, 0)");
        ctx.fillStyle = cleftGrad;
        ctx.beginPath();
        ctx.arc(cleftSx, cleftSy, glowR, 0, Math.PI * 2);
        ctx.fill();
      }

      // Postsynaptic dendritic receptor crescent
      ctx.save();
      ctx.translate(pPost.sx, pPost.sy);
      ctx.rotate(ang);
      ctx.beginPath();
      ctx.arc(2.2 * sc, 0, (isHot ? 4.4 : 3.3) * sc, Math.PI * 0.68, Math.PI * 1.32);
      ctx.strokeStyle = isHot ? "#34d399" : hexToRgba(s.b.color, 0.82 * depthFade);
      ctx.lineWidth = (isHot ? 2.0 : 1.3) * Math.max(0.6, sc);
      ctx.stroke();
      ctx.restore();

      // ONLY draw moving action-potential sparks when genuinely triggered!
      for (const ap of activePulses) {
        const t = ap.reverse ? 1 - ap.progress : ap.progress;
        const pt = quadPt2D(pStart.sx, pStart.sy, pCtrl.sx, pCtrl.sy, pPre.sx, pPre.sy, t);
        const sparkR = 8.5 * sc;
        const sg = ctx.createRadialGradient(pt.x, pt.y, 0.5, pt.x, pt.y, sparkR);
        sg.addColorStop(0, "rgba(255, 255, 255, 0.98)");
        sg.addColorStop(0.45, "rgba(190, 242, 100, 0.85)");
        sg.addColorStop(1, "rgba(52, 211, 153, 0)");
        ctx.fillStyle = sg;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, sparkR, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }

  // 3. Depth-sorted Biological Dendrites + Spines + Neuron Somas (far -> near in 3D!)
  const sortedNodes = state.memNodes.slice();
  if (is3D) {
    sortedNodes.sort((u, v) => v.screen.depth - u.screen.depth);
  }

  for (const n of sortedNodes) {
    if (!n.screen.visible) continue;
    const { sx, sy, scale } = n.screen;
    const active = visibleKeys.has(n.rec.key);
    const isSelected = state.selectedRecordKey === n.rec.key;
    const isHovered = state.memHoveredNode === n;
    const depol = getDepol(n.rec.key);
    const isNeighbor = focusKey && connectedToFocus.has(n.rec.key);
    const depthFade = is3D ? Math.max(0.32, Math.min(1, scale * 1.1)) : 1;
    const nodeAlpha = (!active ? 0.1 : (focusKey && !isNeighbor && !isSelected && !isHovered && depol < 0.05 ? 0.44 : 1)) * depthFade;

    ctx.globalAlpha = nodeAlpha;
    ctx.lineCap = "round";

    // Draw tapering curved dendrites (genuine 3D projection in 3D mode, 2D in 2D mode)
    if (is3D) {
      for (const br of n.branches3d) {
        const p0 = proj(br.x, br.y, br.z);
        const pc = proj(br.cx, br.cy, br.cz);
        const p1 = proj(br.ex, br.ey, br.ez);
        if (!p0.visible || !p1.visible) continue;
        const brAlpha = isSelected || isHovered || depol > 0.1 ? 0.88 : br.depth === 0 ? 0.56 : br.depth === 1 ? 0.36 : 0.22;
        ctx.strokeStyle = isSelected || isHovered || depol > 0.1 ? "#a7f3d0" : hexToRgba(n.color, brAlpha);
        ctx.lineWidth = (br.depth === 0 ? 2.0 : br.depth === 1 ? 1.15 : 0.65) * Math.max(0.45, Math.min(1.6, scale)) * (isSelected ? 1.18 : 1);
        ctx.beginPath();
        ctx.moveTo(p0.sx, p0.sy);
        ctx.quadraticCurveTo(pc.sx, pc.sy, p1.sx, p1.sy);
        ctx.stroke();
      }
    } else {
      for (const br of n.branches2d) {
        const p0 = proj(br.x, br.y, 0);
        const pc = proj(br.cx, br.cy, 0);
        const p1 = proj(br.ex, br.ey, 0);
        const brAlpha = isSelected || isHovered || depol > 0.1 ? 0.88 : br.depth === 0 ? 0.56 : br.depth === 1 ? 0.36 : 0.22;
        ctx.strokeStyle = isSelected || isHovered || depol > 0.1 ? "#a7f3d0" : hexToRgba(n.color, brAlpha);
        ctx.lineWidth = (br.depth === 0 ? 2.0 : br.depth === 1 ? 1.15 : 0.65) * Math.max(0.5, scale) * (isSelected ? 1.18 : 1);
        ctx.beginPath();
        ctx.moveTo(p0.sx, p0.sy);
        ctx.quadraticCurveTo(pc.sx, pc.sy, p1.sx, p1.sy);
        ctx.stroke();
      }
      if (active && (scale >= 0.92 || isSelected || isHovered)) {
        ctx.strokeStyle = hexToRgba(n.color, 0.65);
        ctx.fillStyle = "#ecfccb";
        ctx.lineWidth = 0.7 * scale;
        for (const sp of n.spines2d) {
          const s1 = proj(sp.x1, sp.y1, 0);
          const s2 = proj(sp.x2, sp.y2, 0);
          ctx.beginPath();
          ctx.moveTo(s1.sx, s1.sy);
          ctx.lineTo(s2.sx, s2.sy);
          ctx.stroke();
          ctx.beginPath();
          ctx.arc(s2.sx, s2.sy, 1.15 * scale, 0, Math.PI * 2);
          ctx.fill();
        }
      }
    }

    drawSomaBodyScreen(ctx, n, sx, sy, scale, isSelected, isHovered, depol);

    if (active && (isSelected || isHovered || depol > 0.2 || scale >= 1.65)) {
      ctx.font = `${isSelected || depol > 0.2 ? 600 : 500} 11.5px var(--font-sans)`;
      ctx.fillStyle = isLight ? "#10211b" : "#e8f1ee";
      ctx.textAlign = "center";
      ctx.fillText(String(n.rec.title || "").slice(0, 28), sx, sy + n.r * scale + 15);
    }
  }

  ctx.globalAlpha = 1;
  ctx.restore();
}

function ensureMemoryAnimLoop() {
  if (state.memRafId) return;
  const tick = (now) => {
    const activeAnim = state.memActivePulses.length > 0 || state.memDepolarized.size > 0;
    if ((state.page !== "memory" && !state.cortexStandalone && !$("#cortex-modal")?.open) || !activeAnim) {
      drawMemoryCanvas(now);
      state.memRafId = null;
      return;
    }
    drawMemoryCanvas(now);
    state.memRafId = requestAnimationFrame(tick);
  };
  state.memRafId = requestAnimationFrame(tick);
}

function fireSynapticCascade(seedKeys, { label = "", broadcast = false } = {}) {
  const keys = Array.isArray(seedKeys) ? seedKeys.filter(Boolean) : [seedKeys].filter(Boolean);
  if (!keys.length) return;
  const now = performance.now();
  const seedSet = new Set(keys);
  const hop1Targets = new Set();

  for (const k of keys) {
    state.memDepolarized.set(k, { until: now + 1350, duration: 1350 });
  }

  // Hop 1: direct outgoing & incoming synapses connected to the triggered neuron(s)
  for (const s of state.memSynapses) {
    if (seedSet.has(s.a.rec.key)) {
      state.memActivePulses.push({ synapse: s, start: now, duration: 640, reverse: false });
      hop1Targets.add(s.b.rec.key);
    } else if (seedSet.has(s.b.rec.key)) {
      state.memActivePulses.push({ synapse: s, start: now, duration: 640, reverse: false });
    }
  }

  // Hop 2: downstream cascade propagation (only when Hop 1 reaches downstream neurons)
  for (const s of state.memSynapses) {
    if (hop1Targets.has(s.a.rec.key) && !seedSet.has(s.b.rec.key)) {
      state.memActivePulses.push({ synapse: s, start: now + 520, duration: 680, reverse: false });
    }
  }

  if (label && $("#memory-live-signal")) {
    const badge = $("#memory-live-signal");
    badge.textContent = label;
    badge.classList.remove("hidden");
    clearTimeout(state.memLiveSignalTimer);
    state.memLiveSignalTimer = setTimeout(() => badge.classList.add("hidden"), 4500);
  }

  if (broadcast && state.cortexChannel) {
    try {
      state.cortexChannel.postMessage({ type: "select_and_fire", keys, label });
    } catch {}
  }

  ensureMemoryAnimLoop();
}

function handleLiveActivation(act) {
  if (!act || typeof act !== "object") return;
  const matched = new Set();
  const keyList = act.keys || [];
  const domSet = new Set((act.domains || []).map((d) => String(d).toLowerCase()));
  const opSet = new Set((act.operations || []).map((o) => String(o).toLowerCase()));

  for (const n of state.memNodes) {
    const k = n.rec.key || "";
    if (keyList.some((ak) => k === ak || k.startsWith(ak) || ak.startsWith(k))) {
      matched.add(k);
    } else if (opSet.size && opSet.has(String(n.rec.operation || "").toLowerCase())) {
      matched.add(k);
    }
  }
  // Fallback to domain match if specific contract hash wasn't returned
  if (!matched.size && domSet.size) {
    for (const n of state.memNodes) {
      if (domSet.has(String(n.rec.domain || "").toLowerCase())) {
        matched.add(n.rec.key);
        if (matched.size >= 6) break;
      }
    }
  }

  if (matched.size) {
    const keys = Array.from(matched);
    const routeText = act.route === "moc" ? "ANPM hit" : (act.route || "inference");
    fireSynapticCascade(keys, { label: `⚡ ${routeText} · ${keys.length} pathway${keys.length > 1 ? "s" : ""}` });
  }
}

function connectLiveEvents() {
  if (state.eventSource || typeof EventSource === "undefined") return;
  try {
    const es = new EventSource("/api/events");
    es.addEventListener("activation", (ev) => {
      try {
        const data = JSON.parse(ev.data);
        handleLiveActivation(data);
      } catch {}
    });
    state.eventSource = es;
  } catch {}
}

function hitTestMemoryNode(clientX, clientY) {
  const canvas = $("#memory-canvas");
  const rect = canvas.getBoundingClientRect();
  const sx = clientX - rect.left;
  const sy = clientY - rect.top;
  let best = null;
  let bestD = Infinity;
  // Prefer front-most neuron in 3D when overlapping
  for (const n of state.memNodes) {
    if (!n.screen.visible) continue;
    const hitR = Math.max(13, n.r * n.screen.scale + 6);
    const d = Math.hypot(n.screen.sx - sx, n.screen.sy - sy);
    if (d <= hitR) {
      if (!best || n.screen.depth < best.screen.depth - 12 || d < bestD) {
        best = n;
        bestD = d;
      }
    }
  }
  return best;
}

function hitTestSynapse(clientX, clientY) {
  const canvas = $("#memory-canvas");
  const rect = canvas.getBoundingClientRect();
  const sx = clientX - rect.left;
  const sy = clientY - rect.top;
  let best = null;
  let bestD = 14;
  for (const s of state.memSynapses) {
    if (!s.screenCleft.visible) continue;
    const d = Math.hypot(s.screenCleft.sx - sx, s.screenCleft.sy - sy);
    if (d < bestD) {
      bestD = d;
      best = s;
    }
  }
  return best;
}

function renderMemoryViews() {
  const recs = filteredMemoryRecords();
  $("#memory-filtered-count").textContent = String(recs.length);
  const tbody = $("#memory-table-body");
  tbody.innerHTML = recs
    .map((r) => {
      const sel = r.key === state.selectedRecordKey ? ' class="selected"' : "";
      const c = domainColor(r.domain, state.memory?.domains || []);
      return `<tr${sel} data-rec-key="${esc(r.key)}">
        <td><strong>${esc(r.title)}</strong>${r.operation ? `<div class="muted-note mono">${esc(r.operation)}</div>` : ""}</td>
        <td><span class="pill"><i class="dot" style="background:${c}"></i>${esc(r.domain)}</span></td>
        <td><span class="pill">${esc(r.kind)}</span></td>
        <td class="mono">${esc((r.key || "").slice(0, 12))}</td>
      </tr>`;
    })
    .join("");

  $$("tr[data-rec-key]", tbody).forEach((tr) => {
    tr.addEventListener("click", () => {
      inspectMemoryRecord(tr.dataset.recKey, { triggerPulse: true, broadcast: true });
    });
  });
  requestAnimationFrame(() => drawMemoryCanvas(performance.now()));
}

async function inspectMemoryRecord(key, { triggerPulse = true, broadcast = false } = {}) {
  state.selectedRecordKey = key;
  $$("#memory-table-body tr").forEach((tr) => tr.classList.toggle("selected", tr.dataset.recKey === key));
  if (triggerPulse) {
    fireSynapticCascade([key], { broadcast });
  } else {
    drawMemoryCanvas(performance.now());
  }
  const body = $("#mem-detail-body");
  body.innerHTML = `<p class="muted-note">Loading packed pathway record…</p>`;
  try {
    const source = $("#memory-source").value || "";
    const detail = await apiGet(`/api/memory/record/${encodeURIComponent(key)}?source=${encodeURIComponent(source)}`);
    $("#mem-detail-title").textContent = detail.title || "Pathway";
    $("#mem-detail-kind").textContent = `${detail.domain} · ${detail.kind}`;
    let html = "";
    if (detail.graph) {
      html += `<div class="kv-block"><div class="kv-key">Compiled Graph DAG</div><div id="mem-detail-dag" style="overflow:auto;"></div></div>`;
    }
    for (const f of detail.storage_fields || []) {
      const textVal = String(f.value ?? "");
      const isCode = f.label.includes("JSON") || f.label.includes("Contract") || f.label.includes("evidence") || f.label.includes("opcode") || f.label.includes("operands") || f.label.includes("instructions");
      if (textVal.length > 520) {
        const kb = (textVal.length / 1024).toFixed(1);
        const preview = textVal.slice(0, 220) + "…";
        html += `<div class="kv-block">
          <div class="kv-key">${esc(f.label)}</div>
          <pre class="kv-val${isCode ? " mono" : ""}">${esc(preview)}</pre>
          <details class="payload-details">
            <summary>Expand full payload (${kb} KB)</summary>
            <pre class="kv-val${isCode ? " mono" : ""}">${esc(textVal)}</pre>
          </details>
        </div>`;
      } else {
        html += `<div class="kv-block">
          <div class="kv-key">${esc(f.label)}</div>
          <pre class="kv-val${isCode ? " mono" : ""}">${esc(textVal)}</pre>
        </div>`;
      }
    }
    body.innerHTML = html || `<p class="muted-note">No storage fields available.</p>`;
    if (detail.graph) {
      renderPathwayGraphSvg(detail.graph, $("#mem-detail-dag"));
    }
  } catch (err) {
    body.innerHTML = `<p class="muted-note">Failed to inspect pathway: ${esc(err.message)}</p>`;
  }
}

/* ===================== 3. PIPELINE ATLAS ===================== */
async function loadPipeline() {
  try {
    const data = await apiGet("/api/pipeline");
    state.pipeline = data;
    const atlas = data.atlas || { routes: {}, scenes: [] };
    const routeSel = $("#pipeline-route");
    routeSel.innerHTML = Object.entries(atlas.routes || {})
      .map(([k, v]) => `<option value="${esc(k)}">${esc(v)}</option>`)
      .join("");
    routeSel.value = state.pipeRoute;

    const tabs = $("#pipeline-scene-tabs");
    const labels = data.scene_labels || {};
    const scenes = atlas.scenes || [];
    tabs.innerHTML = scenes
      .map((s, idx) => `<button type="button" role="tab" class="chip${idx === 0 ? " active" : ""}" data-scene-id="${esc(s.id)}" aria-selected="${idx === 0}">${esc(labels[s.id] || s.title || s.id)}</button>`)
      .join("");
    $$("[data-scene-id]", tabs).forEach((btn) => {
      btn.addEventListener("click", () => {
        state.pipeSceneId = btn.dataset.sceneId;
        state.pipeSelectedNode = null;
        $$("[data-scene-id]", tabs).forEach((b) => {
          const act = b === btn;
          b.classList.toggle("active", act);
          b.setAttribute("aria-selected", String(act));
        });
        const sc = (atlas.scenes || []).find((s) => s.id === state.pipeSceneId);
        fitPipelineZoom(sc);
        renderPipelineSvg();
      });
    });
    if (scenes.length) {
      state.pipeSceneId = scenes[0].id;
      fitPipelineZoom(scenes[0]);
      renderPipelineSvg();
    }
  } catch (err) {
    toast(`Pipeline atlas load failed: ${err.message}`);
  }
}

const PIPE_COLORS = {
  io: { stroke: "var(--border-strong)", fill: "var(--surface)", accent: "var(--ink-muted)" },
  anpm: { stroke: "var(--accent)", fill: "var(--accent-soft)", accent: "var(--accent)" },
  engine: { stroke: "var(--neural)", fill: "var(--neural-soft)", accent: "var(--neural)" },
  learn: { stroke: "var(--warn)", fill: "var(--warn-soft)", accent: "var(--warn)" },
  storage: { stroke: "var(--purple)", fill: "var(--purple-soft)", accent: "var(--purple)" },
};

function fitPipelineZoom(scene) {
  const vp = $("#pipeline-svg-viewport");
  if (!vp || !scene) { state.pipeZoom = 1; return; }
  const availW = Math.max(360, vp.clientWidth - 32);
  const availH = Math.max(280, vp.clientHeight - 32);
  const zw = availW / (scene.width || 1200);
  const zh = availH / (scene.height || 640);
  state.pipeZoom = Math.max(0.45, Math.min(1.05, Math.min(zw, zh)));
}

function renderPipelineSvg() {
  const atlas = state.pipeline?.atlas;
  if (!atlas) return;
  const scene = (atlas.scenes || []).find((s) => s.id === state.pipeSceneId) || atlas.scenes[0];
  if (!scene) return;
  $("#pipeline-scene-title").textContent = scene.title || scene.id;
  $("#pipeline-scene-subtitle").textContent = scene.subtitle || "";

  const w = scene.width || 1200;
  const h = scene.height || 640;
  const z = state.pipeZoom;
  const activeRoute = state.pipeRoute;
  const matchesRoute = (routes) => activeRoute === "all" || !routes || routes.includes(activeRoute);

  const lanesSvg = (scene.lanes || [])
    .map((ln) => `<g>
      <rect x="${ln.x || 0}" y="${ln.y || 0}" width="${ln.w || w}" height="${ln.h || 100}" rx="12" fill="var(--surface)" fill-opacity="0.38" stroke="var(--border)" stroke-dasharray="5 5"/>
      ${ln.label ? `<text x="${(ln.x || 0) + 12}" y="${(ln.y || 0) + 18}" fill="var(--ink-dim)" font-size="11" font-weight="700" letter-spacing="0.06em">${esc(ln.label.toUpperCase())}</text>` : ""}
    </g>`)
    .join("");

  const edgesSvg = (scene.edges || [])
    .map((ed) => {
      const on = matchesRoute(ed.routes);
      const pts = (ed.points || []).map((p) => `${p[0]},${p[1]}`).join(" ");
      if (!pts) return "";
      const mid = ed.points[Math.floor(ed.points.length / 2)];
      return `<g opacity="${on ? 0.92 : 0.16}">
        <polyline points="${pts}" fill="none" stroke="${on ? "var(--accent)" : "var(--ink-dim)"}" stroke-width="${on ? 2.1 : 1.2}" marker-end="url(#pipe-arrow)"/>
        ${ed.label && mid ? `<text x="${mid[0]}" y="${mid[1] - 6}" text-anchor="middle" fill="var(--ink-muted)" font-size="10.5" font-family="var(--font-sans)">${esc(ed.label)}</text>` : ""}
      </g>`;
    })
    .join("");

  const nodesSvg = (scene.nodes || [])
    .map((nd) => {
      const on = matchesRoute(nd.routes);
      const pal = PIPE_COLORS[nd.kind] || PIPE_COLORS.io;
      const sel = state.pipeSelectedNode?.id === nd.id;
      const lines = String(nd.label || nd.id).split("\n");
      const startY = nd.y + nd.h / 2 - ((lines.length - 1) * 14) / 2 + 4;
      return `<g class="pipe-node" data-node-id="${esc(nd.id)}" opacity="${on ? 1 : 0.22}" style="cursor:pointer;">
        <rect x="${nd.x}" y="${nd.y}" width="${nd.w}" height="${nd.h}" rx="10" fill="${pal.fill}" stroke="${pal.stroke}" stroke-width="${sel ? 2.8 : 1.5}"/>
        ${lines.map((ln, i) => `<text x="${nd.x + nd.w / 2}" y="${startY + i * 15}" text-anchor="middle" fill="var(--ink)" font-size="12" font-weight="${i === 0 ? 650 : 400}">${esc(ln)}</text>`).join("")}
      </g>`;
    })
    .join("");

  const vp = $("#pipeline-svg-viewport");
  vp.innerHTML = `<svg width="${Math.round(w * z)}" height="${Math.round(h * z)}" viewBox="0 0 ${w} ${h}" role="img" aria-label="${esc(scene.title || "Pipeline diagram")}">
    <defs>
      <marker id="pipe-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
        <path d="M 0 1 L 10 5 L 0 9 z" fill="var(--accent)"/>
      </marker>
    </defs>
    ${lanesSvg}
    ${edgesSvg}
    ${nodesSvg}
  </svg>`;

  $$(".pipe-node", vp).forEach((el) => {
    el.addEventListener("click", () => {
      const nd = (scene.nodes || []).find((n) => n.id === el.dataset.nodeId);
      if (!nd) return;
      state.pipeSelectedNode = nd;
      renderPipelineSvg();
      $("#pipe-node-title").textContent = (nd.label || nd.id).replace(/\n/g, " ");
      $("#pipe-node-kind").textContent = (nd.kind || "stage").toUpperCase();
      $("#pipe-node-detail").innerHTML = `
        <div class="kv-block"><div class="kv-key">Description</div><p class="kv-val">${esc(nd.detail || "No additional notes.")}</p></div>
        <div class="kv-block"><div class="kv-key">Active Routes</div><p class="kv-val mono">${esc((nd.routes || ["all"]).join(" · "))}</p></div>
      `;
    });
  });
}

/* ===================== 4. LEARNING CYCLE ===================== */
function captionize(val) {
  if (!val) return "—";
  const s = String(val).replace(/_/g, " ").trim();
  return s ? s[0].toUpperCase() + s.slice(1) : "—";
}

function fmtCost(row) {
  if (!row || typeof row !== "object") return "—";
  return `${(row.calls ?? 0).toLocaleString()} calls · ${(row.prompt_positions ?? 0).toLocaleString()} prompt · ${(row.decode_positions ?? 0).toLocaleString()} decode`;
}

async function loadLearning() {
  try {
    const data = await apiGet("/api/learning");
    state.learning = data;
    $("#learning-updated").textContent = `Updated ${fmtTime(data.updated_at)}`;

    const errBanner = $("#learning-errors");
    if (data.errors && data.errors.length) {
      errBanner.textContent = data.errors.join(" · ");
      errBanner.classList.remove("hidden");
    } else {
      errBanner.classList.add("hidden");
    }

    const q = data.queue || {};
    const l = data.learning || {};
    const s = data.sleep || {};
    const tc = l.training_cost || {};
    const cfg = q.policy || {};

    $("#badge-queue").textContent = q.pending != null ? String(q.pending) : (q.finished != null ? String(q.finished) : "—");
    $("#kpi-learn-queue").textContent = `${(q.pending ?? 0).toLocaleString()} pending`;
    $("#kpi-learn-queue-sub").textContent = `${(q.finished ?? 0).toLocaleString()} reviewed · ${(q.unanswered ?? 0).toLocaleString()} unanswered`;
    $("#kpi-learn-work").textContent = `${(tc.calls ?? 0).toLocaleString()} calls`;
    $("#kpi-learn-work-sub").textContent = `${(tc.prompt_positions ?? 0).toLocaleString()} prompt · ${(tc.decode_positions ?? 0).toLocaleString()} decode`;
    const modelId = l.model_id ? l.model_id.slice(0, 12) : "No model";
    $("#kpi-learn-model").textContent = modelId;
    $("#kpi-learn-model-sub").textContent = `${(l.examples ?? 0).toLocaleString()} examples · ${l.model_bytes_label || "—"}`;
    const phase = s.enabled ? captionize(s.phase || "idle") : (Object.keys(s).length ? "Disabled" : "Unavailable");
    $("#kpi-learn-sleep").textContent = phase;
    $("#kpi-learn-sleep-sub").textContent = `${(s.pending ?? 0).toLocaleString()} pending · ${(s.completed_cycles ?? 0).toLocaleString()} cycles`;

    $("#learning-policy-note").textContent =
      `Teaching ${captionize(cfg.mode).toLowerCase()} · Batch ${cfg.batch ?? "—"} · RAM reserve ${cfg.reserve ?? "—"}%`;

    const events = Array.isArray(l.events) ? l.events : [];
    const decisions = Array.from(new Set(events.map((r) => captionize(r.decision)))).sort();
    const filterSel = $("#learning-decision-filter");
    const prevFilter = state.learningFilter;
    filterSel.innerHTML = [`<option value="ALL">All decisions</option>`]
      .concat(decisions.map((d) => `<option value="${esc(d)}">${esc(d)}</option>`))
      .join("");
    filterSel.value = decisions.includes(prevFilter) ? prevFilter : "ALL";
    state.learningFilter = filterSel.value;

    renderLearningTable();
    renderLearningInspector();
  } catch (err) {
    toast(`Learning refresh failed: ${err.message}`);
  }
}

function filteredLearningEvents() {
  const events = Array.isArray(state.learning?.learning?.events) ? state.learning.learning.events : [];
  if (state.learningFilter === "ALL") return events;
  return events.filter((r) => captionize(r.decision) === state.learningFilter);
}

function renderLearningTable() {
  const rows = filteredLearningEvents();
  $("#learning-items-count").textContent = String(rows.length);
  const tbody = $("#learning-items-body");
  if (!rows.length) {
    tbody.innerHTML = `<tr><td colspan="4" class="muted-note">Reviewed V2 lessons will appear here. Open the Queue (5W) tab to inspect router queue items.</td></tr>`;
    return;
  }
  if (state.selectedLessonIdx >= rows.length) state.selectedLessonIdx = 0;
  tbody.innerHTML = rows
    .map((r, idx) => {
      const subj = r.subject && r.subject !== "Request" ? r.subject : (r.prompt || "—");
      const sel = idx === state.selectedLessonIdx ? ' class="selected"' : "";
      return `<tr${sel} data-lesson-idx="${idx}">
        <td class="mono muted-note">${esc(fmtTime(r.time))}</td>
        <td>${esc(String(subj).slice(0, 96))}</td>
        <td><span class="pill pill-anpm">${esc(captionize(r.decision))}</span></td>
        <td class="mono">${esc(fmtDuration(r.elapsed_ms))}</td>
      </tr>`;
    })
    .join("");
  $$("tr[data-lesson-idx]", tbody).forEach((tr) => {
    tr.addEventListener("click", () => {
      state.selectedLessonIdx = Number(tr.dataset.lessonIdx);
      $$("tr[data-lesson-idx]", tbody).forEach((row) => row.classList.toggle("selected", row === tr));
      state.learningTab = "lesson";
      syncLearningSubtabs();
      renderLearningInspector();
    });
  });
}

function syncLearningSubtabs() {
  $$("#learning-subtabs .subtab").forEach((btn) => {
    btn.setAttribute("aria-selected", String(btn.dataset.learnTab === state.learningTab));
  });
}

function renderLearningInspector() {
  const host = $("#learning-detail-body");
  const data = state.learning;
  if (!data) return;
  const l = data.learning || {};
  const s = data.sleep || {};
  const q = data.queue || {};
  const kv = (pairs) => pairs
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([k, v, mono]) => `<div class="kv-block"><div class="kv-key">${esc(k)}</div><pre class="kv-val${mono ? " mono" : ""}">${esc(v)}</pre></div>`)
    .join("");

  if (state.learningTab === "lesson") {
    const rows = filteredLearningEvents();
    const row = rows[state.selectedLessonIdx];
    if (!row) {
      host.innerHTML = `<div class="kv-block"><div class="kv-key">No lesson selected</div><p class="kv-val">Select a reviewed V2 lesson on the left, or switch to Model update / Sleep / Queue (5W).</p></div>`;
      return;
    }
    host.innerHTML = kv([
      ["Decision", captionize(row.decision)],
      ["Subject", row.subject && row.subject !== "Request" ? row.subject : null],
      ["Observed request", row.prompt],
      ["Knowledge gap", row.gap ? captionize(row.gap) : null],
      ["Reason", row.reason],
      ["Teacher positions", fmtCost(row), true],
      ["New examples", row.examples != null ? Number(row.examples).toLocaleString() : null, true],
      ["Review time", `${fmtTime(row.time)} · ${fmtDuration(row.elapsed_ms)}`, true],
      ["Pathway contract", row.contract_id, true],
      ["Previous version", row.previous, true],
      ["Candidate version", row.candidate, true],
      ["Serving version", row.model_id, true],
      ["Teacher request ID", row.teacher_id, true],
    ]);
  } else if (state.learningTab === "model") {
    const last = l.last_update || {};
    host.innerHTML = kv([
      ["Last update decision", last.decision ? captionize(last.decision) : "No update recorded"],
      ["Language learning", l.enabled ? "Enabled" : "Disabled"],
      ["Reason", last.reason],
      ["Update duration", last.elapsed_ms != null ? fmtDuration(last.elapsed_ms) : null, true],
      ["Active model", l.model_id, true],
      ["Previous version", last.previous, true],
      ["Candidate version", last.candidate, true],
      ["Model size", l.model_bytes_label || (l.model_bytes != null ? `${l.model_bytes} B` : null), true],
      ["V2 training examples", (l.examples ?? 0).toLocaleString(), true],
      ["V2 teacher work", fmtCost(l.training_cost), true],
      ["Counting scope", "V2 examples and teacher work come from recorded semantic lessons. Queue counts include older and non-semantic work. Up to 100 recent lessons are shown."],
    ]);
  } else if (state.learningTab === "sleep") {
    const res = s.last_result || {};
    host.innerHTML = kv([
      ["Consolidation phase", s.enabled ? captionize(s.phase || "idle") : "Disabled"],
      ["Admitted changes waiting", (s.pending ?? 0).toLocaleString(), true],
      ["Completed cycles", (s.completed_cycles ?? 0).toLocaleString(), true],
      ["Manual request", s.manual_pending ? "Queued" : null],
      ["Last decision", res.status ? captionize(res.status) : null],
      ["Serving layout", res.selected],
      ["Reason", res.reason],
      ["Last error", s.last_error],
      ["Next retry", s.retry_at ? fmtTime(s.retry_at) : null, true],
    ]);
  } else {
    const items = (q.last_cycle && q.last_cycle.items) || [];
    let html = items.map((it) => {
      const fw = it.five_w || {};
      const lines = [["Who", fw.who], ["What", fw.what], ["When", fw.when], ["Where", fw.where], ["Why", fw.why]]
        .filter(([, v]) => v)
        .map(([k, v]) => `${k}: ${v}`).join("\n");
      return `<div class="kv-block"><div class="kv-key">${esc(captionize(it.decision))} · ${esc(it.proposed_domain || it.classification || it.kind || "Observation")}</div><pre class="kv-val">${esc(lines || it.prompt || "—")}</pre></div>`;
    }).join("");
    if (data.coverage && typeof data.coverage === "object") {
      html += `<div class="kv-block"><div class="kv-key">Teaching Coverage Snapshot</div><pre class="kv-val mono">${esc(JSON.stringify(data.coverage, null, 2))}</pre></div>`;
    }
    host.innerHTML = html || `<p class="muted-note">No queue items recorded.</p>`;
  }
}

function syncLearningAutoRefresh() {
  if (state.learningTimer) {
    clearInterval(state.learningTimer);
    state.learningTimer = null;
  }
  if (state.page === "learning" && $("#learning-auto-refresh").checked) {
    state.learningTimer = setInterval(loadLearning, 5000);
  }
}

/* ===================== 5. TRAINING & SLEEP ===================== */
async function loadTraining() {
  try {
    const data = await apiGet("/api/training");
    state.training = data;
    const pol = data.policy || {};
    $("#sleep-mode").value = pol.mode || "manual";
    $("#sleep-idle").value = pol.idle_seconds ?? 60;
    $("#sleep-min-changes").value = pol.min_changes ?? 8;
    $("#sleep-tz").value = pol.timezone || "Asia/Tokyo";
    $("#sleep-win-start").value = pol.window_start || "";
    $("#sleep-win-end").value = pol.window_end || "";

    const lr = (data.sleep && data.sleep.last_result) || {};
    const kv = $("#sleep-last-result");
    kv.innerHTML = [
      ["Completed Cycles", data.sleep?.completed_cycles ?? "—"],
      ["Candidates", lr.candidate_count ?? "—"],
      ["Changes Processed", lr.changes ?? "—"],
      ["Completed At", fmtTime(lr.completed_at)],
    ]
      .map(([k, v]) => `<div class="kv-block"><div class="kv-key">${k}</div><div class="kv-val mono">${esc(v)}</div></div>`)
      .join("");

    const runs = data.runs || [];
    const topicSel = $("#training-topic");
    if (topicSel && !topicSel.options.length && Array.isArray(data.topics)) {
      topicSel.innerHTML = data.topics.map((t) => `<option value="${esc(t)}">${esc(t)}</option>`).join("");
    }
    if ($("#training-prompt") && !$("#training-prompt").value && data.default_prompt) {
      $("#training-prompt").value = data.default_prompt;
    }
    $("#training-runs-count").textContent = String(runs.length);
    const list = $("#training-trace-list");
    if (!runs.length) {
      list.innerHTML = `<p class="muted-note" style="padding:8px;">No recorded continual training traces found in archive.</p>`;
    } else {
      list.innerHTML = runs
        .map((r, i) => `<button type="button" class="history-item" data-trace-idx="${i}">
          <span class="history-prompt">${esc(r.study)} · ${esc(r.file)}</span>
          <span class="history-meta"><span>${esc((r.prompt || r.summary || "").slice(0, 72))}</span></span>
        </button>`)
        .join("");
      $$("[data-trace-idx]", list).forEach((btn) => {
        btn.addEventListener("click", () => {
          $$("[data-trace-idx]", list).forEach((b) => b.classList.remove("active"));
          btn.classList.add("active");
          const run = runs[Number(btn.dataset.traceIdx)];
          $("#training-trace-detail").innerHTML = `<pre class="code-block mono">${esc(JSON.stringify(run.data, null, 2))}</pre>`;
        });
      });
    }
  } catch (err) {
    toast(`Training load failed: ${err.message}`);
  }
}

/* ===================== 6 & 7. STUDIES (BENCHMARKS & EXPERIMENTS) ===================== */
async function loadStudies(refresh = false) {
  try {
    const data = await apiGet(`/api/studies${refresh ? "?refresh=1" : ""}`);
    state.studiesMeta = data;
    $("#badge-studies").textContent = String(data.total || 0);
    const iterSel = $("#studies-iteration");
    iterSel.innerHTML = [`<option value="ALL">All iterations (${data.total})</option>`]
      .concat((data.iterations || []).map((it) => `<option value="${esc(it.name)}">${esc(it.name)} (${it.count})</option>`))
      .join("");
    renderStudiesList();
    if (data.studies.length && state.activeStudyId == null) {
      openStudy(data.studies[0].id);
    }
  } catch (err) {
    toast(`Studies load failed: ${err.message}`);
  }
}

function renderStudiesList() {
  if (!state.studiesMeta) return;
  const q = ($("#studies-search").value || "").trim().toLowerCase();
  const iter = $("#studies-iteration").value || "ALL";
  const list = state.studiesMeta.studies.filter((s) => {
    if (iter !== "ALL" && s.iteration !== iter) return false;
    if (!q) return true;
    return (s.title || "").toLowerCase().includes(q) || (s.description || "").toLowerCase().includes(q) || (s.folder || "").toLowerCase().includes(q);
  });
  $("#studies-count").textContent = String(list.length);
  const host = $("#study-list");
  host.innerHTML = list
    .map((s) => {
      const act = s.id === state.activeStudyId ? " active" : "";
      return `<button type="button" class="history-item${act}" data-study-id="${s.id}">
        <span class="history-prompt">${esc(s.title)}</span>
        <span class="history-meta">
          <span class="pill">${esc(s.iteration || "study")}</span>
          <span class="mono">${s.metric_count}M · ${s.case_count}C</span>
        </span>
      </button>`;
    })
    .join("");
  $$("[data-study-id]", host).forEach((btn) => {
    btn.addEventListener("click", () => openStudy(Number(btn.dataset.studyId)));
  });
}

async function openStudy(id) {
  state.activeStudyId = id;
  $$("#study-list .history-item").forEach((b) => b.classList.toggle("active", Number(b.dataset.studyId) === id));
  $("#study-body").innerHTML = `<p class="muted-note">Loading study archive…</p>`;
  try {
    const detail = await apiGet(`/api/studies/${id}`);
    state.activeStudyData = detail;
    state.caseFilterGroup = "ALL";
    state.caseFilterOutcome = "ALL";
    $("#study-title").textContent = detail.title;
    $("#study-desc").textContent = (detail.overview && detail.overview.purpose) || detail.description || "";
    renderStudyBody();
  } catch (err) {
    $("#study-body").innerHTML = `<p class="muted-note">Failed to load study: ${esc(err.message)}</p>`;
  }
}

function syncStudySubtabs() {
  $$("#study-subtabs .subtab").forEach((btn) => {
    btn.setAttribute("aria-selected", String(btn.dataset.studyTab === state.studyTab));
  });
}

function renderStudyBody() {
  const s = state.activeStudyData;
  const host = $("#study-body");
  if (!s) return;

  if (state.studyTab === "measurements") {
    const metrics = s.metrics || [];
    if (!metrics.length) {
      host.innerHTML = `<p class="muted-note">No recorded measurement rows in this study.</p>`;
      return;
    }
    host.innerHTML = `<div class="table-wrapper" tabindex="0" role="region" aria-label="Study measurements">
      <table class="data-table">
        <thead><tr><th>Measure</th><th>Result</th><th>Scope</th></tr></thead>
        <tbody>
          ${metrics.map((m) => `<tr><td><strong>${esc(m.label)}</strong></td><td class="mono" style="color:var(--accent);font-weight:650;">${esc(m.value)}</td><td class="muted-note">${esc(m.scope)}</td></tr>`).join("")}
        </tbody>
      </table>
    </div>`;
  } else if (state.studyTab === "overview") {
    const ov = s.overview;
    if (ov && typeof ov === "object" && Object.keys(ov).length) {
      host.innerHTML = Object.entries(ov)
        .map(([k, v]) => `<div class="kv-block"><div class="kv-key">${esc(k.replace(/_/g, " "))}</div><p class="kv-val">${esc(typeof v === "string" ? v : JSON.stringify(v, null, 2))}</p></div>`)
        .join("");
    } else {
      host.innerHTML = `<div class="kv-block"><div class="kv-key">Description</div><p class="kv-val">${esc(s.description || "No overview provided.")}</p></div>`;
    }
  } else if (state.studyTab === "cases") {
    const cases = s.cases || [];
    if (!cases.length) {
      host.innerHTML = `<p class="muted-note">No individual case rows recorded for this study.</p>`;
      return;
    }
    host.innerHTML = `<div class="table-wrapper" tabindex="0" role="region" aria-label="Study cases">
      <table class="data-table">
        <thead><tr><th>Case</th><th>Group</th><th>Status</th><th>Expected</th><th>Predicted</th></tr></thead>
        <tbody>
          ${cases.slice(0, 200).map((c) => {
            const ok = c.correct === true;
            const badge = ok ? `<span class="pill pill-anpm">✓ Pass</span>` : (c.correct === false ? `<span class="pill pill-danger">✕ Miss</span>` : `<span class="pill pill-warn">● ${esc(c.status || "Info")}</span>`);
            return `<tr>
              <td class="mono">${esc(c.name || c.id || "—")}</td>
              <td>${esc(c.group || "—")}</td>
              <td>${badge}</td>
              <td class="mono">${esc(String(c.expected ?? "—").slice(0, 80))}</td>
              <td class="mono">${esc(String(c.predicted ?? "—").slice(0, 80))}</td>
            </tr>`;
          }).join("")}
        </tbody>
      </table>
    </div>`;
  } else if (state.studyTab === "method") {
    const method = s.method || [];
    host.innerHTML = method.length
      ? method.map((m) => `<div class="kv-block"><div class="kv-key">${esc(m.label)}</div><p class="kv-val">${esc(m.value)}</p></div>`).join("")
      : `<p class="muted-note">No methodology entries recorded.</p>`;
  } else if (state.studyTab === "sources") {
    const sources = s.sources || [];
    host.innerHTML = sources.length
      ? sources.map((src) => `<div class="kv-block"><div class="kv-key">${esc(src.label)} · <span class="mono">${esc(src.path)}</span></div><pre class="code-block mono">${esc(src.content || "(empty or binary file)")}</pre></div>`).join("")
      : `<p class="muted-note">No source artifacts linked.</p>`;
  }
}

/* ===================== Wire All Event Listeners ===================== */
function initEvents() {
  // Primary nav
  $$(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => openPage(btn.dataset.page));
  });

  // Global refresh
  $("#btn-global-refresh").addEventListener("click", () => {
    refreshHealth();
    if (state.page === "inference") initInference();
    else if (state.page === "memory") loadMemory($("#memory-source").value);
    else if (state.page === "pipeline") loadPipeline();
    else if (state.page === "learning") loadLearning();
    else if (state.page === "training") loadTraining();
    else loadStudies(true);
    toast("Refreshed");
  });

  // Inference
  $("#ask-form").addEventListener("submit", runAskStream);
  $("#btn-render-scene").addEventListener("click", () => {
    const prompt = ($("#prompt-input").value || "").trim();
    if (!prompt) { toast("Enter a scene prompt first."); return; }
    runSceneRender(prompt, $("#opt-offline").checked ? "anpm-only" : "hybrid");
  });
  $("#btn-attach-png").addEventListener("click", () => $("#png-file-input").click());
  $("#png-file-input").addEventListener("change", async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    if (file.type && file.type !== "image/png" && !file.name.toLowerCase().endsWith(".png")) {
      toast("Only PNG images are supported.");
      return;
    }
    const reader = new FileReader();
    reader.onload = async () => {
      try {
        const res = await apiPost("/api/upload-image", { filename: file.name, data_base64: reader.result });
        state.attachment = res;
        $("#attachment-thumb").src = res.url;
        $("#attachment-name").textContent = res.filename;
        $("#attachment-size").textContent = res.size_label;
        $("#attachment-bar").classList.remove("hidden");
        toast(`Attached ${res.filename}`);
      } catch (err) {
        toast(`Attachment failed: ${err.message}`);
      }
    };
    reader.readAsDataURL(file);
    e.target.value = "";
  });
  $("#btn-clear-attachment").addEventListener("click", () => {
    state.attachment = null;
    $("#attachment-bar").classList.add("hidden");
  });
  $("#prompt-input").addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
      e.preventDefault();
      $("#ask-form").requestSubmit();
    }
  });
  $("#btn-reset-conv").addEventListener("click", async () => {
    const r = await apiPost("/api/conversation/reset", {});
    $("#conv-turn-badge").textContent = `T${r.turn || 0}`;
    toast("Started a fresh conversation thread");
  });
  $("#history-search").addEventListener("input", () => renderHistory(state.history));

  // Inference subtabs
  $$("[data-inf-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.infTab;
      $$("[data-inf-tab]").forEach((b) => b.setAttribute("aria-selected", String(b === btn)));
      $$("[data-inf-panel]").forEach((p) => { p.hidden = p.dataset.infPanel !== target; });
    });
  });

  // Memory controls & canvas interactions
  $("#memory-source").addEventListener("change", (e) => {
    state.memoryDomain = "ALL";
    state.selectedRecordKey = null;
    loadMemory(e.target.value);
  });
  $("#memory-search").addEventListener("input", (e) => {
    state.memorySearch = e.target.value;
    renderMemoryViews();
  });
  $$("[data-mem-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      $$("[data-mem-mode]").forEach((b) => b.classList.toggle("active", b === btn));
      $("#memory-workspace").dataset.mode = btn.dataset.memMode;
      requestAnimationFrame(() => { fitMemoryCamera(); drawMemoryCanvas(); });
    });
  });
  // 3D / 2D dimension toggle
  $$("[data-cortex-dim]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.cortexDim = btn.dataset.cortexDim;
      $$("[data-cortex-dim]").forEach((b) => b.classList.toggle("active", b === btn));
      const hint = $("#cortex-controls-hint");
      if (hint) {
        hint.textContent = state.cortexDim === "3d"
          ? "Drag to orbit 3D · Shift+drag to pan · Scroll to zoom · Click neuron to fire"
          : "Drag to pan 2D · Scroll to zoom · Click neuron to fire";
      }
      fitMemoryCamera();
      drawMemoryCanvas(performance.now());
    });
  });

  $("#btn-mem-fit").addEventListener("click", () => {
    state.memCam.yaw = 0.42;
    state.memCam.pitch = 0.28;
    fitMemoryCamera();
    drawMemoryCanvas(performance.now());
  });
  $("#btn-mem-in").addEventListener("click", () => {
    state.memCam.zoom = Math.min(4.2, state.memCam.zoom * 1.25);
    drawMemoryCanvas(performance.now());
  });
  $("#btn-mem-out").addEventListener("click", () => {
    state.memCam.zoom = Math.max(0.22, state.memCam.zoom / 1.25);
    drawMemoryCanvas(performance.now());
  });
  $("#btn-mem-fire").addEventListener("click", () => {
    if (state.selectedRecordKey) {
      fireSynapticCascade([state.selectedRecordKey], { label: "⚡ Selected circuit", broadcast: true });
    } else if (state.memNodes.length) {
      inspectMemoryRecord(state.memNodes[0].rec.key, { triggerPulse: true, broadcast: true });
    }
  });
  $("#opt-synapses-only").addEventListener("change", (e) => {
    state.memSynapsesOnly = e.target.checked;
    drawMemoryCanvas(performance.now());
  });
  $("#btn-mem-retry").addEventListener("click", () => loadMemory($("#memory-source").value));

  // Front-up Top-Layer Modal Dialog (with closedby="any" + fallback)
  const cortexModal = $("#cortex-modal");
  const modalHost = $("#cortex-modal-host");
  const mapCard = $("#memory-map-card");
  const memPrimary = $(".memory-primary");
  if (cortexModal && modalHost && mapCard && memPrimary) {
    $("#btn-mem-front").addEventListener("click", () => {
      if (cortexModal.open) return;
      modalHost.appendChild(mapCard);
      cortexModal.showModal();
      requestAnimationFrame(() => {
        resizeMemoryCanvas();
        fitMemoryCamera();
        drawMemoryCanvas(performance.now());
      });
    });
    $("#btn-close-cortex-modal").addEventListener("click", () => cortexModal.close());
    cortexModal.addEventListener("close", () => {
      memPrimary.prepend(mapCard);
      requestAnimationFrame(() => {
        resizeMemoryCanvas();
        fitMemoryCamera();
        drawMemoryCanvas(performance.now());
      });
    });
    if (!("closedBy" in HTMLDialogElement.prototype)) {
      cortexModal.addEventListener("click", (event) => {
        if (event.target !== cortexModal) return;
        const rect = cortexModal.getBoundingClientRect();
        const inside = rect.top <= event.clientY && event.clientY <= rect.top + rect.height &&
          rect.left <= event.clientX && event.clientX <= rect.left + rect.width;
        if (!inside) cortexModal.close();
      });
    }
  }

  // Emergent Pop-Out Window (?view=cortex) — native Electron window when in Electron, else browser popup
  $("#btn-mem-popout").addEventListener("click", () => {
    if (window.anpmDesktop && typeof window.anpmDesktop.openCortexWindow === "function") {
      window.anpmDesktop.openCortexWindow();
      return;
    }
    const win = window.open(
      `${window.location.origin}/?view=cortex`,
      "anpm-neural-cortex",
      "popup,width=1260,height=840,resizable=yes",
    );
    if (!win) {
      toast("Pop-up blocked — allow pop-ups or use Front-up view.");
    } else {
      win.focus();
    }
  });

  // Always-on-top pin toggle when running inside Electron emergent window
  if (window.anpmDesktop && state.cortexStandalone && $("#btn-mem-pin")) {
    const pinBtn = $("#btn-mem-pin");
    pinBtn.classList.remove("hidden");
    let pinned = false;
    pinBtn.addEventListener("click", async () => {
      pinned = !pinned;
      await window.anpmDesktop.setAlwaysOnTop(pinned);
      pinBtn.classList.toggle("btn-primary", pinned);
      pinBtn.classList.toggle("btn-ghost", !pinned);
      pinBtn.textContent = pinned ? "📌 Pinned" : "📌 Pin";
    });
  }

  // Cross-window sync (main console <-> popped-out 3D cortex window)
  if (state.cortexChannel) {
    state.cortexChannel.addEventListener("message", (ev) => {
      const msg = ev.data || {};
      if (msg.type === "select_and_fire" && Array.isArray(msg.keys) && msg.keys.length) {
        if (state.memNodes.length) {
          inspectMemoryRecord(msg.keys[0], { triggerPulse: false, broadcast: false });
          fireSynapticCascade(msg.keys, { label: msg.label || "", broadcast: false });
        }
      }
    });
  }

  const stageEl = $("#memory-canvas-stage");
  if (stageEl && typeof ResizeObserver !== "undefined") {
    const ro = new ResizeObserver(() => {
      if ((state.page === "memory" || state.cortexStandalone || cortexModal?.open) && state.memNodes.length) {
        resizeMemoryCanvas();
        drawMemoryCanvas(performance.now());
      }
    });
    ro.observe(stageEl);
  }

  const canvas = $("#memory-canvas");
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  canvas.addEventListener("mousedown", (e) => {
    state.memCam.dragging = true;
    state.memCam.moved = false;
    state.memCam.dragMode = (state.cortexDim === "3d" && !e.shiftKey && e.button !== 2) ? "orbit" : "pan";
    state.memCam.lx = e.clientX;
    state.memCam.ly = e.clientY;
  });
  window.addEventListener("mouseup", () => { state.memCam.dragging = false; });
  canvas.addEventListener("mousemove", (e) => {
    const tip = $("#memory-tooltip");
    if (state.memCam.dragging) {
      const dx = e.clientX - state.memCam.lx;
      const dy = e.clientY - state.memCam.ly;
      if (Math.abs(dx) > 2 || Math.abs(dy) > 2) state.memCam.moved = true;
      if (state.memCam.dragMode === "orbit") {
        state.memCam.yaw += dx * 0.0075;
        state.memCam.pitch = Math.max(-1.42, Math.min(1.42, state.memCam.pitch + dy * 0.0075));
      } else {
        state.memCam.panX += dx;
        state.memCam.panY += dy;
      }
      state.memCam.lx = e.clientX;
      state.memCam.ly = e.clientY;
      tip.classList.add("hidden");
      drawMemoryCanvas(performance.now());
      return;
    }
    const hit = hitTestMemoryNode(e.clientX, e.clientY);
    const syn = hit ? null : hitTestSynapse(e.clientX, e.clientY);
    const changed = hit !== state.memHoveredNode || syn !== state.memHoveredSynapse;
    state.memHoveredNode = hit;
    state.memHoveredSynapse = syn;
    const rect = canvas.getBoundingClientRect();
    if (hit) {
      tip.innerHTML = `<strong>${esc(hit.rec.title)}</strong>
        <div class="muted-note mono">${esc(hit.morphology)} neuron · ${esc(hit.rec.domain)}</div>
        <div class="muted-note mono">${hit.synapseDegree} synapses · Click to fire</div>`;
      tip.style.left = `${Math.min(rect.width - 250, e.clientX - rect.left + 14)}px`;
      tip.style.top = `${Math.max(8, e.clientY - rect.top - 10)}px`;
      tip.classList.remove("hidden");
      canvas.style.cursor = "pointer";
    } else if (syn) {
      const lk = syn.link;
      const types = lk.input_type || lk.output_type ? `${lk.input_type || "?"} → ${lk.output_type || "?"}` : lk.kind || "synapse";
      tip.innerHTML = `<strong>Synapse · ${esc(lk.role || "link")}</strong>
        <div class="muted-note mono">${esc(types)}</div>
        <div class="muted-note">${esc(syn.a.rec.title)} → ${esc(syn.b.rec.title)}</div>`;
      tip.style.left = `${Math.min(rect.width - 250, e.clientX - rect.left + 14)}px`;
      tip.style.top = `${Math.max(8, e.clientY - rect.top - 10)}px`;
      tip.classList.remove("hidden");
      canvas.style.cursor = "pointer";
    } else {
      tip.classList.add("hidden");
      canvas.style.cursor = "grab";
    }
    if (changed) drawMemoryCanvas(performance.now());
  });
  canvas.addEventListener("mouseleave", () => {
    state.memHoveredNode = null;
    state.memHoveredSynapse = null;
    $("#memory-tooltip").classList.add("hidden");
    drawMemoryCanvas(performance.now());
  });
  canvas.addEventListener("click", (e) => {
    if (state.memCam.moved) return;
    const hit = hitTestMemoryNode(e.clientX, e.clientY);
    if (hit) {
      inspectMemoryRecord(hit.rec.key, { triggerPulse: true, broadcast: true });
      return;
    }
    const syn = hitTestSynapse(e.clientX, e.clientY);
    if (syn) {
      inspectMemoryRecord(syn.b.rec.key, { triggerPulse: false, broadcast: false });
      state.memActivePulses.push({ synapse: syn, start: performance.now(), duration: 640, reverse: false });
      state.memDepolarized.set(syn.a.rec.key, { until: performance.now() + 950, duration: 950 });
      ensureMemoryAnimLoop();
    }
  });
  canvas.addEventListener("dblclick", (e) => {
    const hit = hitTestMemoryNode(e.clientX, e.clientY);
    if (!hit) return;
    if (state.cortexDim === "2d") {
      const targetZoom = 1.95;
      state.memCam.zoom = targetZoom;
      state.memCam.panX = -hit.x2 * targetZoom;
      state.memCam.panY = -hit.y2 * targetZoom;
    } else {
      state.memCam.zoom = Math.min(3.0, Math.max(1.6, state.memCam.zoom * 1.45));
      state.memCam.panX = -(hit.screen.sx - canvas.getBoundingClientRect().width / 2 - state.memCam.panX);
      state.memCam.panY = -(hit.screen.sy - canvas.getBoundingClientRect().height / 2 - state.memCam.panY);
    }
    inspectMemoryRecord(hit.rec.key, { triggerPulse: true, broadcast: true });
    drawMemoryCanvas(performance.now());
  });
  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    state.memCam.zoom = Math.max(0.22, Math.min(4.2, state.memCam.zoom * factor));
    drawMemoryCanvas(performance.now());
  }, { passive: false });
  window.addEventListener("resize", () => {
    if (state.page === "memory" || state.cortexStandalone || cortexModal?.open) drawMemoryCanvas(performance.now());
  });

  // Pipeline controls
  $("#pipeline-route").addEventListener("change", (e) => {
    state.pipeRoute = e.target.value;
    renderPipelineSvg();
  });
  $("#btn-pipe-in").addEventListener("click", () => { state.pipeZoom = Math.min(2.2, state.pipeZoom * 1.18); renderPipelineSvg(); });
  $("#btn-pipe-out").addEventListener("click", () => { state.pipeZoom = Math.max(0.45, state.pipeZoom / 1.18); renderPipelineSvg(); });
  $("#btn-pipe-fit").addEventListener("click", () => {
    const atlas = state.pipeline?.atlas;
    const scene = atlas && ((atlas.scenes || []).find((s) => s.id === state.pipeSceneId) || atlas.scenes[0]);
    fitPipelineZoom(scene);
    renderPipelineSvg();
  });

  // Learning & Training
  $("#learning-auto-refresh").addEventListener("change", syncLearningAutoRefresh);
  $("#btn-jump-sleep").addEventListener("click", () => openPage("training"));
  $("#learning-decision-filter").addEventListener("change", (e) => {
    state.learningFilter = e.target.value;
    state.selectedLessonIdx = 0;
    renderLearningTable();
    renderLearningInspector();
  });
  $$("#learning-subtabs .subtab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.learningTab = btn.dataset.learnTab;
      syncLearningSubtabs();
      renderLearningInspector();
    });
  });
  $("#opt-semantic-mode").addEventListener("change", (e) => {
    const hints = {
      off: "Semantic reader off — using existing ANPM engine",
      shadow: "Shadow — compares V2 semantic plan in trace; original engine answers",
      assist: "Assist — V2 semantic reader can answer or clarify when checks pass",
    };
    $("#ask-status-hint").textContent = hints[e.target.value] || "Ready";
  });

  $("#sleep-policy-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      await apiPost("/api/sleep/policy", {
        mode: $("#sleep-mode").value,
        idle_seconds: Number($("#sleep-idle").value),
        min_changes: Number($("#sleep-min-changes").value),
        timezone: $("#sleep-tz").value.trim(),
        window_start: $("#sleep-win-start").value.trim(),
        window_end: $("#sleep-win-end").value.trim(),
      });
      $("#sleep-feedback").textContent = "Policy saved to native store.";
      toast("Sleep consolidation policy updated");
    } catch (err) {
      $("#sleep-feedback").textContent = err.message;
      toast(err.message);
    }
  });

  $("#btn-trigger-sleep").addEventListener("click", async () => {
    try {
      await apiPost("/api/sleep/trigger", {});
      toast("Sleep consolidation requested");
      loadTraining();
    } catch (err) {
      toast(`Trigger failed: ${err.message}`);
    }
  });

  // Live continual training controls (anpm-train / anpm-order-training)
  async function launchTrainingJob(mode) {
    const btns = ["#btn-train-lessons", "#btn-train-compare", "#btn-train-inkling"].map((s) => $(s));
    btns.forEach((b) => { if (b) b.disabled = true; });
    const statusEl = $("#training-job-status");
    statusEl.textContent = `Starting ${mode}…`;
    statusEl.classList.remove("hidden");
    try {
      let job = await apiPost("/api/training/run", {
        mode,
        topic: $("#training-topic")?.value || "",
        prompt: $("#training-prompt")?.value || "",
      });
      state.activeTrainingJob = job.id;
      while (job.status === "running") {
        statusEl.textContent = `${job.message} (${job.elapsed_s}s)`;
        await new Promise((r) => setTimeout(r, 450));
        job = await apiGet(`/api/training/status/${encodeURIComponent(job.id)}`);
      }
      statusEl.textContent = `${job.message} (${job.elapsed_s}s)`;
      if (job.result) {
        $("#training-trace-detail").innerHTML = `<pre class="code-block mono">${esc(JSON.stringify(job.result, null, 2))}</pre>`;
      } else if (job.log_tail) {
        $("#training-trace-detail").innerHTML = `<pre class="code-block mono">${esc(job.log_tail)}</pre>`;
      }
      toast(job.message);
      await loadTraining();
    } catch (err) {
      statusEl.textContent = `Error: ${err.message}`;
      toast(`Training job failed: ${err.message}`);
    } finally {
      btns.forEach((b) => { if (b) b.disabled = false; });
    }
  }
  $("#btn-train-lessons").addEventListener("click", () => launchTrainingJob("train"));
  $("#btn-train-compare").addEventListener("click", () => launchTrainingJob("compare"));
  $("#btn-train-inkling").addEventListener("click", () => launchTrainingJob("inkling-only"));

  // Studies
  $("#studies-search").addEventListener("input", renderStudiesList);
  $("#studies-iteration").addEventListener("change", renderStudiesList);
  $$("#study-subtabs .subtab").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.studyTab = btn.dataset.studyTab;
      syncStudySubtabs();
      renderStudyBody();
    });
  });
}

/* ===================== Boot ===================== */
async function boot() {
  if (window.anpmDesktop) {
    document.body.classList.add("electron-app");
  }
  initTheme();
  initEvents();
  connectLiveEvents();

  if (state.cortexStandalone) {
    document.body.classList.add("cortex-standalone");
    document.title = "ANPM · 3D Neural Pathway Cortex";
    $("#memory-workspace").dataset.mode = "map";
    openPage("memory");
    await refreshHealth();
    return;
  }

  await Promise.all([refreshHealth(), initInference()]);
  // Preload badge counts in background without blocking initial paint
  apiGet("/api/memory").then((d) => { $("#badge-memory").textContent = String(d.total || 0); }).catch(() => {});
  apiGet("/api/studies").then((d) => { $("#badge-studies").textContent = String(d.total || 0); }).catch(() => {});
  apiGet("/api/learning").then((d) => {
    if (d.queue && d.queue.pending != null) $("#badge-queue").textContent = String(d.queue.pending);
    else if (d.queue && d.queue.finished != null) $("#badge-queue").textContent = String(d.queue.finished);
  }).catch(() => {});
  setInterval(refreshHealth, 15000);
}

boot();
