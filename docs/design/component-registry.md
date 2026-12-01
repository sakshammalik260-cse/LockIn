# Component registry

Exactly 20 documented component **contract groups**, each with slash-separated named variants/subcomponents. This count is table rows, not independent React exports or implementations. Source DESIGN_SYSTEM.md §4; no React component library was built. Gallery HTML is inert reference/demo material.

| ID | Source component group | Required behavior | Status |
|---|---|---|---|
| C01 | Button / IconButton | primary, lime, secondary, ghost, danger; disabled, loading, focus, hover; accessible name for icon-only; prevent double submit; spinner plus text. | planned |
| C02 | TextField / Select / Textarea | visible label, helper, required indicator, field error linked by aria-describedby, disabled/read-only, autocomplete where relevant. | planned |
| C03 | Checkbox / Radio / Switch | native semantics or accessible Radix primitives; switch is immediate preference, checkbox is multi-select; keyboard Space; visible labels. | planned |
| C04 | Tabs / Filters | selected plus text/border, keyboard arrow navigation for ARIA tabs; URL state for meaningful filters; reset filters. | planned |
| C05 | Nav / Drawer / Breadcrumb | active aria-current=page; drawer Escape, trap focus and restore trigger; role-based route visibility plus server authorization. | planned |
| C06 | Dialog / Confirm | title, explanatory consequence, cancel, action; danger for irreversible operation; no background interaction; restore focus. | planned |
| C07 | Card / Section / Callout | headings, content, optional action; no nested interactive targets; callouts for mentor/source context; cards not mandatory layout. | planned |
| C08 | TaskRow / Timeline | title, due date, effort, status, reschedule; optimistic UI only if rollback on failure; completion is not mastery. | planned |
| C09 | Progress / EvidenceBadge | progressbar with name/value if determinate; unknown = “Not assessed” not 0%; evidence count, confidence, time and model version in details. | planned |
| C10 | Chart / Table | units, accessible title, data table alternative, text labels, sorting announced; use real values and explain missing data. | planned |
| C11 | SkillNode / Graph | prerequisite direction, status + icon, keyboard/list alternative, zoom/pan/reset; selected node opens evidence detail. | planned |
| C12 | CodeEditor / VerdictPanel | language selector, accessible editor, run/submit/cancel; queued/running/terminal, stale results labeled; no hidden cases rendered. | planned |
| C13 | MentorPanel / Citation | context chips, sources, streaming/stop/retry; explicit opt-in to saved context; untrusted source text rendered safely; no automatic writes. | planned |
| C14 | Media / PaperReader | caption toggle, transcript, source/license, page/section navigation; no autoplay audio; external paper link if full text unavailable. | planned |
| C15 | Planner / Calendar | keyboard-friendly agenda alternative, timezone, fixed commitments, capacity, preview/confirm; conflicts and stale-plan states. | planned |
| C16 | FileUpload / EvidenceItem | type/size hint, upload progress, retry/cancel, source/review status; sanitize URLs; private by default. | planned |
| C17 | Toast / InlineAlert | status message announced without moving focus; error remains until resolved; toast not sole record; no timeout for crucial decisions. | planned |
| C18 | Empty / Skeleton / Error | meaningful next action, same-layout skeleton, retry with correlation ID when helpful; no synthetic scores. | planned |
| C19 | CommandPalette | Ctrl/Cmd+K, search permitted routes, arrow/Enter/Escape; no destructive direct execution. | planned |
| C20 | FocusMode | explicit start/pause/reset/exit, timer based on elapsed timestamps, no mastery awarded for timer alone; avoid forced engagement. | planned |

Global completion: mobile, both themes, keyboard/screen reader, contrast, loading/empty/error, authorization where relevant, meaningful success/failure tests. Component dependencies are derived from screen behaviors; no generated implementation assumed.
