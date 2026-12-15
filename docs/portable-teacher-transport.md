# Connecting a teacher to ANPM

The outbound connector asks a model to propose a lesson. The inbound service lets a client read ANPM’s guide, submit a proposal and ask the resulting ANPM a question. Registered proposals use the same local capability verifiers on both routes. The discovery endpoint instead asks the configured text teacher for observations and applies the source-grounded count verifier.

## Outbound model connection

Set the following variables in the WSL process that runs training. The background worker inherits them when it starts.

| Variable | Meaning |
| --- | --- |
| `ANPM_TEACHER_ADAPTER` | `native` (default) selects the instrumented Inkling observer. `http` selects chat completions. An existing local `module:function` selects a Python adapter. |
| `ANPM_TEACHER_URL` | For HTTP, the full chat completions URL, a `/v1` base URL, or a host using the default `/v1/chat/completions` path. HTTP is accepted on loopback. Other hosts use HTTPS. |
| `ANPM_TEACHER_MODEL` | Exact model identifier returned by the server. The HTTP connector requires this value. |
| `ANPM_TEACHER_API_KEY` | Optional outbound bearer credential. A local llama.cpp service can run without it. |
| `ANPM_TEACHER_TIMEOUT_S` | Overall HTTP request deadline in seconds. Default 120 and maximum 600. |
| `ANPM_TEACHER_HTTP_STRUCTURED` | `json_schema` (default) sends a response-format schema. `prompt` asks for JSON in text when a provider lacks that feature. Both settings validate the decoded result locally. |
| `ANPM_TEACHER_HTTP_GRAMMAR` | Set to `on` only if the configured server accepts the llama.cpp `grammar` extension. Default `off`. |
| `ANPM_TEACHER_REVISION` | Optional exact match against a vendor’s `model_revision` response field. Requires the provider to report that field. |
| `ANPM_NATIVE_URL` | Address of the compatible instrumented native engine. Defaults to the existing WSL observer at port 18769. |

The following settings point at a local chat completions server. Set the identifier and port to match the server you select.

```bash
export ANPM_TEACHER_ADAPTER=http
export ANPM_TEACHER_URL=http://127.0.0.1:18870/v1
export ANPM_TEACHER_MODEL='your-served-model-id'
```

From Python, call `moc_connected_teacher.request_teacher(messages, max_tokens=..., response_schema=schema)`. An exact-choice lesson can use `choices=["…", "…"]`. The returned `structured` value passes the supplied local Draft 2020-12 schema. The same validator is available as `validate_structured(value, schema)` during admission and transport. Duplicate fields, nonfinite JSON numbers, off-document schema references, truncated structured output and model-ID mismatches fail validation. The pinned observer uses bounded JSON grammar and local schema checks. The HTTP connector uses the common chat completions request and response format. [Chat completions reference](https://developers.openai.com/api/reference/resources/chat) · [llama.cpp server](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)

`teacher_configuration()` exposes a stable pre-request identity and `capabilities()` describes the connector. The receipt contains a request ID, response stop status, identity, elapsed time and `usage`. Native prompt and decode counts use `usage.kind=native_positions`. HTTP counters use `provider_tokens` with nullable `input`, `output`, and `total`. A missing usage block produces `unavailable`, with null counts. HTTP leaves the native `prompt_rows` and `decode_rows` null. A model alias and endpoint fingerprint identify a service. A provider-reported revision or a separate weight-file digest is needed to identify a particular weight image. A held lesson retains its provider identity across retries.

## Inbound teaching service

The C++ executable and compatibility launcher use the same native host. To initiate an outbound capability lesson, add `--teach CAPABILITY LESSON_ID` to the executable's store arguments. That command exits after the local verifier returns. It uses the configured teacher and its receipt. Discovery, wording and offline query run through the domain-aware host. A custom embedder using the low-level server without discovery hooks receives HTTP 503 for those discovery requests. [Measured host comparison](experiments/2026-12-15-semantic/api/README.md)

Run the service in WSL against the store you intend to change. The native service serializes writers and permits reads of published records during discovery. The lower-level ABI keeps custom callbacks serialized. The service accepts at most eight concurrent local connections. By default the server accepts same-host clients on port 18871. The bearer secret for this endpoint is `ANPM_TEACHING_SERVER_TOKEN`. The service binds only to a numeric loopback address, validates Host and Origin, accepts bounded JSON bodies, and closes requests after one reply.

```bash
"${ANPM_BUILD_DIR:?set the Release directory}/anpm-portable-server" \
  --host 127.0.0.1 --port 18871 --store /path/to/the/selected/checkpoint
curl -sS http://127.0.0.1:18871/v1/describe
curl -sS -H 'Content-Type: application/json' --data-binary @lesson.json \
  http://127.0.0.1:18871/v1/lessons
curl -sS http://127.0.0.1:18871/v1/lessons/lesson-001
curl -sS -H 'Content-Type: application/json' --data '{"prompt":"A new question"}' \
  http://127.0.0.1:18871/v1/ask
```

When a bearer credential is configured, send it as the `Authorization: Bearer …` request header. The server accepts these inputs.

| Route | Request and response |
| --- | --- |
| `GET /v1/describe` | Returns the guide, current generation and registered capabilities with their proposal schemas. The `example_induction` field lists active induced concepts, learned aliases, ports and input domains. |
| `POST /v1/lessons` | JSON object with `capability`, `lesson_id`, `proposal`, `receipt` and optional `expected_generation`. The receipt includes `id`, `teacher_identity` with `adapter` and `model`, `finish_reason`, and optional `usage`, `elapsed_ms` and `answer`. If supplied, the raw JSON answer and decoded response must each match the proposal. When no raw answer is supplied, the receipt retains a null answer. The verifier returns admission or a withholding reason. Repeating the same observation is idempotent. |
| `GET /v1/lessons/{id}` | Returns the registered or discovered lesson’s persisted decision, pending state or 404 for an unknown lesson. |
| `POST /v1/discover` | Accepts `{"lesson_id":"…","lesson":"…"}`. The configured teacher supplies examples and source quotations for a bounded count rule. ANPM verifies and records the decision. |
| `GET /v1/discover/{id}/evidence` | Exports the checked v2 observation packet for an admitted discovery. |
| `POST /v1/discover/import` | Accepts the exported JSON packet directly. The local destination needs compatible admitted consumer ports. It requalifies the observation without a model call. |
| `POST /v1/ask` | Accepts `{"prompt":"…"}`. It invokes the local offline answer path. Unrecognized requests defer with zero teacher calls. |

The receipt provided to `POST /v1/lessons` identifies a **client-asserted source**. A bearer credential authenticates the client’s permission to submit. The local verifier independently checks executable behavior. To establish provider provenance from a model service, use the outbound connector and its recorded response. [Discovery protocol and transfer examples](portable-teaching.md#discover-a-quantity-concept-from-an-example-lesson) · [Measured study and assets](experiments/2026-12-13-portable-teachers/) · [Transport and API tests](experiments/2026-12-13-portable-teachers/transport/combined-tests.log)
