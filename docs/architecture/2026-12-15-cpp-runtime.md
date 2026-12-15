# ANPM system architecture (after the C++20 migration, 2026-12-15)

Historical snapshot before the semantic routing pilot. For the current request path, ownership of learning and remaining Python code, see the [new pipeline and measurements](../experiments/2026-12-15-semantic/README.md) and [language inventory](../implementation-language.md).

The [independent handoff audit](../verification/2026-12-15-handoff/README.md) records which paths ran from the desktop and headless CLI, the live memory counters, and current limits in timing and evidence verification.

---

## 1. Layered view

```mermaid
flowchart TD
    subgraph Clients["Clients"]
        TK["Tk desktop (path_desktop.py, *_desktop.py, *_view.py)"]
        PY["Python ctypes shims (scripts/moc_*.py) used by desktop and tests"]
        SERVE["anpm-serve (C++ CLI)"]
        TRAIN["anpm-train (C++ CLI)"]
        CONS["anpm-consolidate (C++ CLI)"]
        PSRV["anpm-portable-server (loopback HTTP/1.0)"]
        RACE["anpm-race (C++ CLI)"]
        THREE["Scene renderer (Three.js + Chromium, research/scene-renderer)"]
    end

    subgraph Engine["Layer 3A: request engine (libanpm_engine)"]
        ASK["anpm_engine_ask: ask_moc waterfall"]
        CONV["conversation and attachments"]
        PLAN["conditional plan and request plan"]
        RTXT["learned text router"]
        PHR["phrase memory and learning"]
        NC["next-concept scorer (no numpy)"]
        IV["interval induction"]
    end

    subgraph Domains["Layers 3B to 4: domain libraries"]
        CORE["domains_core: calendar, temperature, percentage, public binding, missing slot, clarification, numeric"]
        GRD["grounded: grounded ops, OCR/vision, oven, scene memory/bridge, museum"]
        RET["retail: money order, learned order, offer scope, retail context, fixed price, linear factor, goods apps"]
        PUR["purchase: roles, lexicon, semantics, wording, receipt engine"]
        IND["induced: induced programs, transfer, choice clauses/roles, repeated choices"]
        CNT["counting: all 41 count modules"]
        REL["relations: role projection, events, discrete and scalar relations"]
        SCI["science: multi-port rates, intervals, part quantity, transfer, explanations, capacity, food science"]
        RCE["race + report_teacher: event reader, report lessons"]
    end

    subgraph Learning["Layers 1B, 2, 5: learning and maintenance"]
        WRK["workers: router-teaching queue, agenda, curricula, phase3 batch, evidence audit"]
        PORT["portable: teaching claims (ATC1), bundles, offline answers, server"]
        SLP["sleep: auto-sleep, cycles, generations, component dedup, numeric dendrites"]
    end

    subgraph Transport["Layer 1A: transport (libanpm_transport)"]
        HTTP["HTTP(S) client, TLS 1.2+, deadlines, redaction"]
        NATIVE["native Inkling client, JSON Schema, GBNF"]
        SUP["supervisor: fork/setsid, RAM guard, exit 75"]
    end

    subgraph Foundation["Layer 0: foundation"]
        STORE["store: canonical store, graph codec, goods IR, context links, RAM guard"]
        ARENA["arena + direct: exact rational graph execution, packed plans"]
        INDEX["packed index: immutable sorted key directory"]
    end

    DISK[("~/.local/state/anpm/pathways")]
    LLM["llama-server: Inkling 2 Mini, 127.0.0.1:18767"]
    EXT["Optional external HTTP teacher"]

    TK --> PY
    PY --> Engine
    PY --> Domains
    PY --> Learning
    SERVE --> Engine
    TRAIN --> WRK
    CONS --> SLP
    PSRV --> PORT
    RACE --> RCE
    THREE -. renders scenes for .-> GRD

    Engine --> Domains
    Engine --> Learning
    Engine --> Transport
    WRK --> Domains
    WRK --> Transport
    Domains --> Foundation
    Learning --> Foundation
    Transport --> LLM
    Transport --> EXT
    Foundation --> DISK
```

Every `libanpm_*.so` and all five CLIs have been checked with `ldd`. None of them links `libpython`.

---

## 2. Native targets and dependencies

```mermaid
flowchart LR
    index[anpm_index]
    arena[anpm_arena]
    store[anpm_store]
    race[anpm_race]
    rt[anpm_report_teacher]
    transport[anpm_transport]
    portable[anpm_portable]
    sleep[anpm_sleep]
    core[anpm_domains_core]
    grounded[anpm_grounded]
    retail[anpm_retail]
    purchase[anpm_purchase]
    induced[anpm_induced]
    counting[anpm_counting]
    relations[anpm_relations]
    science[anpm_science]
    workers[anpm_workers]
    engine[anpm_engine]

    store --> index
    race --> index
    sleep --> store & index & arena
    portable --> store
    transport --> store
    core --> store & arena
    grounded --> store & arena
    retail --> store & arena & transport
    purchase --> store & arena & transport
    induced --> store & portable & transport
    counting --> store & portable & transport
    science --> store & portable & transport
    relations --> store & race & rt & transport & index
    workers --> core & grounded & retail & purchase & induced & counting & relations & science & sleep & portable & transport & race & rt
    engine --> core & grounded & retail & purchase & induced & counting & relations & science & sleep & portable & transport & race
```

| Target | CTest | What it covers |
| --- | --- | --- |
| `anpm_index`, `anpm_arena` (+direct) | #1–3 | Packed key directory; exact rational DAG execution |
| `anpm_race`, `anpm_report_teacher`, `anpm-race` | #8–9 | Study 39 race reader and report lessons |
| `anpm_store` | #10 | Canonical store, `.apm` codec, graph codec, goods IR, `.acl` links, RAM guard |
| `anpm_transport` | #11 | HTTP/TLS, native Inkling client, schema validation, supervisor |
| `anpm_portable`, `anpm-portable-server` | #12 | Teaching claims, bundles, loopback server |
| `anpm_sleep`, `anpm-consolidate` | #13 | Auto-sleep, cycles, generations, component dedup, dendrites |
| `anpm_domains_core` | #14 | Calendar, temperature, percentage, public binding, numeric |
| `anpm_grounded` | #15 | Grounded ops, OCR, oven, scene memory/bridge |
| `anpm_retail` | #16 | Money order, offer scope, retail context, fixed price, linear factor, goods |
| `anpm_induced` | #17 | Induced programs, transfer, choice roles, repeated choices |
| `anpm_relations` | #18 | Roles, events, discrete and scalar relations |
| `anpm_purchase` | #19 | Purchase roles/wording/semantics, receipt engine |
| `anpm_science` | #20 | Rates, intervals, part quantity, transfer, explanations, capacity, food |
| `anpm_counting` | #21 | All 41 counting modules |
| `anpm_workers`, `anpm-train` | #22 | Router-teaching queue, agenda, curricula, phase3, evidence audit |
| `anpm_engine`, `anpm-serve` | #23 | Request waterfall, conversation, plans, text router, phrases, next concept |

CTests #4–7 are Python-driven integration tests (environment probe, viewer replay, desktop composition, calendar integration).

---

## 3. One request, end to end

```mermaid
sequenceDiagram
    participant U as User
    participant C as Client (desktop, anpm-serve)
    participant E as libanpm_engine
    participant D as Domain library
    participant S as Store and arena
    participant T as libanpm_transport
    participant L as Inkling (llama-server)
    participant Q as router-teaching-v1 queue

    U->>C: prompt (+ optional PNG, clock, zone)
    C->>E: anpm_engine_ask(store, prompt, options)
    E->>E: validate, conversation context, sleep generation pin
    loop Waterfall in priority order
        E->>D: domain serve(store, prompt)
        D->>S: lookup_execution(contract)
        alt Admitted pathway binds the full request
            S-->>D: program, graph, evidence
            D->>S: execute on arena (exact rationals)
            D-->>E: run JSON (answer, stages, admission = hit)
            E-->>C: route = moc, prompt_rows = decode_rows = 0
        else No match
            D-->>E: 0 (try next handler)
        end
    end
    E->>T: fallback: native_control(prompt, history)
    T->>L: completion
    L-->>T: answer, finish_reason, token counts
    T-->>E: metered receipt
    E->>Q: enqueue observation (durable, deduplicated)
    E-->>C: route = inkling, answer
```

### Waterfall order (from `moc_client._ask_resident`)

```mermaid
flowchart TD
    A["Scene bridge (scene_spec)"] --> B["100 receipt-role clarification"]
    B --> C["110 missing slot"] --> D["120/130 count clarification handoff and serve"]
    D --> E["140 repeated choices (+ choice-role veto)"] --> F["150 portable purchase / induced route"]
    F --> G["160 linear factor"] --> H["170/180 receipt equation, purchase roles"]
    H --> I["190 discrete relation"] --> J["200 two-port frames"] --> K["210 fixed price"]
    K --> L["220 interval induction"] --> M["230-250 three-port, rate alias, rate composition"]
    M --> N["260 event scope"] --> O["270 role projection"] --> P["280 scalar relation"]
    P --> Q["290/300 capacity, food science"] --> R["310 goods apps"]
    R --> S["320-340 part quantity, count lesson, transfer"]
    S --> T["400 conditional plan"] --> U["410 calendar compound"] --> V["420 numeric multi-question"]
    V --> W["430 money composition / learned order"] --> X["440 retail live"] --> Y["450 grounded desktop"]
    Y --> Z["Core skills: calendar, temperature, percentage, public binding"]
    Z --> AA["500 concept explanation, compound, general explanation"]
    AA --> AB["Clarification checks, then teacher fallback"]
```

`anpm_engine_register_handler(name, priority, cb, ctx)` lets new domains join at any slot without editing the engine.

---

## 4. Learning loop: fallback → verified pathway

```mermaid
flowchart LR
    F["Teacher fallback answer"] --> Q["router-teaching-v1/pending (durable, deduplicated, flock)"]
    Q --> W["Worker run_once (cycle.lock, heartbeat, RAM guard)"]
    W --> N["Nomination probe: which domain?"]
    N --> QL["Domain qualifier (counting, purchase, science, ...)"]
    QL --> V{"Independent checks: changed inputs, counterfactuals, source grounding, schema"}
    V -- pass --> AD["Admit: .apm checkpoint + evidence + claim (ATC1)"]
    V -- fail --> WH["Withheld receipt (done/ or unanswered/)"]
    AD --> DL["Dendrite discovery: typed .acl links"]
    AD --> SL["Sleep notified (learning events)"]
    SL --> GEN["Consolidated generation: shared components, packed image"]
    GEN --> SERVE["Serving pins the new generation"]
    AD --> SERVE
```

A teacher answer alone never publishes a pathway. Admission requires the domain's own verification, and the evidence is stored with the record so `anpm-train --evidence-audit` can recheck it later. On the live store that audit passes for 169/169 checkpoints, 70 claims, 75 witnesses, 54 explanation proofs and 866 router receipts.

---

## 5. Sleep and consolidation

```mermaid
stateDiagram-v2
    [*] --> Idle
    Idle --> Pending: admission or learning event
    Pending --> Pending: more changes (coalesce)
    Pending --> Waiting: min_changes reached
    Waiting --> Running: idle_seconds elapsed, inside window, RAM ok
    Running --> Yield: foreground request arrives
    Yield --> Running: foreground done
    Running --> Candidate: propose layouts (packed, shared, direct)
    Candidate --> Publish: outputs identical and p95 latency acceptable
    Candidate --> Retain: check fails
    Publish --> Idle: new generation is serving, old one kept for rollback
    Retain --> Idle
```

---

## 6. On-disk store (`~/.local/state/anpm/pathways`)

| Path | Format | Contents |
| --- | --- | --- |
| `*.apm` | canonical checkpoint | 169 admitted pathways: contract, program, graph, evidence |
| `context-links/*.acl` | typed link | 68 dendrites between pathways |
| `router-teaching-v1/` | `ARTR1` + bplist00, JSON receipts | Router bank (gen 41, 59 rules), pending/done/unanswered queue |
| `teaching-v1/claims/` | `ATC1` index + witnesses | Verification claims |
| `explanations-v1/` | `AXS1`/`AXC1`/`AXG1` | Explanation memory and proofs |
| `retail-context/`, `offer-scope/` | `ARSC1`, `AOSC1` | Retail scope checkpoints |
| `routers/money-order-v1.json` | JSON | Learned order router |
| `phrase-lessons-v1/bindings.bin` | `ANPMphr1` | Phrase decisions |
| `sleep-v1/`, `consolidated-v1/` | JSON + packed images | Sleep state, consolidated generations |
| scene pathways | `SCN1` blobs | 17 scene pathways |

---

## 7. What still runs through Python

This is the honest state after this session. Every subsystem now has a C++20 implementation, and the standalone CLIs run without Python. The Python entry points have not been fully retired yet.

| Area | C++ status | What the Python path does today |
| --- | --- | --- |
| Domain serving (all handlers) | Implemented and called | Python `handle()` functions call the C++ serve function first and keep the old Python code as a fallback for unflushed stores and for test monkeypatches |
| Request orchestration | `anpm_engine_ask` + `anpm-serve` implement the whole waterfall | `moc_client.ask_moc` is still the desktop entry point. It runs the waterfall in Python, and each step calls into C++ |
| Teaching and qualification | `*_teach` / `*_qualify` C ABIs exist for every domain; `anpm-train` runs the worker loop | `moc_router_cycle.run_once` and most domain `qualify()` functions are still Python. Only `active_model`, `status`, `write_durable` and `review_issue` delegate |
| Sleep | Full C++ in `libanpm_sleep` + `anpm-consolidate` | `moc_auto_sleep`, `moc_sleep_direct`, `moc_sleep_dispatch` still run their Python scheduler |
| Desktop, viewers, experiments, tests | Stay in Python by design | Tk UI, study drivers, 173 test modules |

The next migration step is to make the Python entry points (`ask_moc`, `run_once`, the qualifiers, auto-sleep) thin calls into `anpm_engine_ask`, `anpm_router_cycle_run_once` and the sleep ABI. After that, Priority 5 (removing the Python fallbacks) can start.
