# Symbol table — <document / case id>

One row per symbol per meaning. `Source class` is mandatory:
`document` (defined in the material — pinpoint it), `inferred`
(forced by usage — state the basis), `external` (general knowledge,
labelled as such), `undefined` (no definition found — say so).

| Symbol | Meaning (as defined) | Source class | Definition locator (section / page / eq.) | Unit (as stated) | Stated range / domain | Occurrences |
|---|---|---|---|---|---|---|
| `E_k` | kinetic energy | document | §2, sentence before eq. (1) | J | ≥ 0 | eq. (1) |
| `m` | mass | document | §2 notation paragraph | kg | > 0 | eq. (1), (4) |
| `v` | speed | document | §2 notation paragraph | m/s | not stated | eq. (1) |
| `k` | — | undefined | searched §2–§4, no definition | not stated | not stated | eq. (7) |

## Notation conflicts

| Glyph | Meaning A (locator) | Meaning B (locator) | Reading used in this audit, and why |
|---|---|---|---|
| `k` | rate constant (§3) | spring constant (§5) | Per-formula: eq. (7) uses §3 meaning (same section); flagged wherever cross-section |

## Undefined symbols (never guessed)

- `k` in eq. (7): no definition in the material. Dimensional and
  numeric checks depending on `k` report "unknown"; conclusions
  involving eq. (7) are scoped to structure only.
