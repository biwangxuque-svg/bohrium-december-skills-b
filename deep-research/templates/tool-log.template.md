# Tool log — one JSON object per line (tool-log.jsonl)

Each executed step appends one line. Fields:

- `seq` — sequence number (1-based, in execution order)
- `sub_question` — SQ id the step serves (or `shared` when one
  retrieval serves several sub-questions; list them in `serves`)
- `tool` — search / screen / parse / calculate / fetch …
- `params` — the actual parameters used (query string, filters,
  file path, …)
- `result` — return summary (hit count, identifiers, rows)
- `status` — `ok` | `empty` | `error` | `retry` | `degraded`
- `note` — failure reason, protocol change, or degradation detail

Example lines:

```json
{"seq": 1, "sub_question": "SQ1", "tool": "search", "params": {"query": "magnetic nanoparticle phosphate adsorption capacity", "source": "provided corpus"}, "result": {"hits": 41}, "status": "ok", "note": ""}
{"seq": 2, "sub_question": "SQ1", "tool": "screen", "params": {"rules": "primary studies with isotherm or kinetics data"}, "result": {"screened": 9, "excluded": 32}, "status": "ok", "note": ""}
{"seq": 3, "sub_question": "SQ3", "tool": "search", "params": {"query": "regeneration cycles capacity retention"}, "result": {"hits": 0}, "status": "empty", "note": "broadened once per protocol change PC-1"}
```
