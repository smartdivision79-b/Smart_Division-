# Smart Division — Grounded AI Assistant Contract (Phase 5)

## 1. Core Boundaries
- **Geometry Engine Calculates**: `subdivision_engine.py` partitions polygons using exact projected meters (`CRS`). The AI never fabricates parcel areas, plot coordinates, or validation statuses.
- **Validation Engine Verifies**: `layout_validator.py` evaluates CRS, polygon validity, containment, overlaps, gaps, area reconciliation, road access, and hard constraints.
- **AI Explains & Proposes**: The assistant answers project questions strictly from read-only DB/metric records (`tool_trace.grounding_sources`), asks clarifying questions when intent is ambiguous, and prepares structured `AiAction` proposals with `requires_confirmation: true`.
- **No Silent Writes or Approvals**: Sending a prompt (`POST /projects/{project_id}/assistant/messages`) never creates layouts, alters preferences, or casts votes. Every mutation requires an explicit call to `POST /ai-actions/{action_id}/confirm` (`decision: "confirm" | "reject"`).

## 2. Privacy & Project Isolation
- Conversations are scoped per `(project_id, user_id)` inside `ai_conversations`, `ai_messages`, and `ai_actions`.
- `require_project_access` blocks cross-project requests (`403 Forbidden`).
- Private `User.email` and `Owner.contact_reference` values are excluded from the read-only context passed to the assistant.

## 3. Supported Intents (`AiIntent`)
| Intent | Purpose | Creates Action? |
|---|---|---|
| `explain` | Summarize project state, CRS/parcel area, and workflow/disclaimer notes | No |
| `why_explain` | Explain numeric plot areas, frontages, validation checks, and fairness trade-offs | No |
| `compare` | Compare candidate scorecards side-by-side via `fairness.build_layout_comparison_summary` | No |
| `collect` | Capture explicit landowner preference once owner and hard/soft priority are unambiguous | Yes (`save_owner_preference`) |
| `edit_request` | Propose deterministic road side (`north`/`south`/`east`/`west`), width, or mode change | Yes (`request_layout_regeneration`) |
| `generate` | Propose new candidate generation batch from current parcel & constraints | Yes (`request_layout_regeneration`) |
| `approval` | Propose vote on an explicit non-invalid layout (`Option A` / layout ID) | Yes (`cast_layout_vote`) |
| `clarification` | Ask user to disambiguate owner, hard-vs-soft rule, road side, or target layout | No |

## 4. Ambiguity & Offline Fallback
- Vague requests (e.g., `"Owner 2 wants a corner plot"` without saying hard constraint vs soft preference, or `"Move the road"` without direction) return `clarification` and do not create an `AiAction`.
- When `AI_PROVIDER=none` or no API key is configured, the assistant operates 100% deterministically offline with full read-only grounding and confirmation-gated execution.
