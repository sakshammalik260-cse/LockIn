# LockIn — Design System V1.0
**Digital Campus × Midnight Studio | 26 November 2026 | Implementation proposal for team review**

## 1. Baseline and non-negotiables
Derived from the approved LockIn_UI_Prototype.html and PRD/SDD V1.0. The original prototype remains the reference; this is a specification and component demonstration, not a replacement application. Keep all FR-01–FR-30. P0/P1/P2 are release order, not scope cuts. Preserve primary black-background LockIn logo; the compact mark in the prototype is a UI experiment. Use a flat, quiet interface, editorial headings, purposeful whitespace and selective lime/lavender accents. No persistent neon glow, decorative glass, generic AI robot art, or repeated card grids on every screen. Real data and server authority take precedence over attractive numbers.

## 2. Visual foundations
Use tokens.css; semantic aliases rather than hard-coded page colors. Light: paper #F5F3ED, surface #FFFEFA, ink #20211E, muted #686B62, line #DCDED4. Dark: #131513, #1C1F1B, #F2F2E9, #A4A89B, #363A32. Lime #D4F542 is used for selection, emphasis and dark-mode primary actions with dark text; on a lime feature panel use the prototype's ink primary button. Lavender is a quiet mentor/learning surface (#E0D9FF light, #353047 dark); accent text #6A50B3 / #C4B4FF. Decorative borders are not sufficient for form boundaries: use control-border. Semantic success, warning, danger and info have both a foreground and a background; never communicate a state with color alone. Logo palette stays distinct from app palette.

Typography proposal: Space Grotesk headings, Geist body, Instrument Serif editorial accent, JetBrains Mono code and metadata. These fonts are not embedded in the reference or gallery; use fallbacks until licensed font assets are installed. Body 16/24 px for reading, 14/21 for compact app controls, 12/18 for secondary metadata, 18/27 section text, 22/28 section headings, 28/34 page subheading, 36/43 title, responsive 34–58 display. Serif only for a short emphasis, never long navigation. Code 14/21, tabular figures for scores/time. Keep prose ≤72 characters per line.

Spacing scale 4, 8, 12, 16, 20, 24, 32, 40, 48, 64 px. 6px controls, 9px cards, 12px dialogs, pill badges only when meaningful. Borders 1px, no default card shadow; shadow only for raised menus/dialogs. 120ms hover and 200ms drawer transitions; reduced motion removes nonessential animation. Never use motion for critical feedback alone.

## 3. Responsive application shell
Desktop >1100px: 226px fixed sidebar, 65px topbar, content max 1500px, outer padding 32px, dashboard two-column ~60:40. Tablet 801–1100: 200px sidebar, 22px padding, 2-column cards, secondary panels may collapse. <=800: sidebar becomes modal drawer, 20px content padding, one-column primary layout. <=500: 14–16px padding, 57px topbar, stacked cards, full-width actions, one-column planner. Preserve 44px interactive targets, 320px minimum viewport support, no document-wide horizontal scroll; code and large tables scroll locally with labels. On mobile use tabs for statement/editor/results rather than tiny split panes; skill graph provides a list view. Sticky controls must not obscure focused elements. Use route-level headings and breadcrumbs for deep pages.

## 4. Component contracts (React implementation targets)
| Component | Required variants / behavior |
|---|---|
| Button / IconButton | primary, lime, secondary, ghost, danger; disabled, loading, focus, hover; accessible name for icon-only; prevent double submit; spinner plus text. |
| TextField / Select / Textarea | visible label, helper, required indicator, field error linked by aria-describedby, disabled/read-only, autocomplete where relevant. |
| Checkbox / Radio / Switch | native semantics or accessible Radix primitives; switch is immediate preference, checkbox is multi-select; keyboard Space; visible labels. |
| Tabs / Filters | selected plus text/border, keyboard arrow navigation for ARIA tabs; URL state for meaningful filters; reset filters. |
| Nav / Drawer / Breadcrumb | active aria-current=page; drawer Escape, trap focus and restore trigger; role-based route visibility plus server authorization. |
| Dialog / Confirm | title, explanatory consequence, cancel, action; danger for irreversible operation; no background interaction; restore focus. |
| Card / Section / Callout | headings, content, optional action; no nested interactive targets; callouts for mentor/source context; cards not mandatory layout. |
| TaskRow / Timeline | title, due date, effort, status, reschedule; optimistic UI only if rollback on failure; completion is not mastery. |
| Progress / EvidenceBadge | progressbar with name/value if determinate; unknown = “Not assessed” not 0%; evidence count, confidence, time and model version in details. |
| Chart / Table | units, accessible title, data table alternative, text labels, sorting announced; use real values and explain missing data. |
| SkillNode / Graph | prerequisite direction, status + icon, keyboard/list alternative, zoom/pan/reset; selected node opens evidence detail. |
| CodeEditor / VerdictPanel | language selector, accessible editor, run/submit/cancel; queued/running/terminal, stale results labeled; no hidden cases rendered. |
| MentorPanel / Citation | context chips, sources, streaming/stop/retry; explicit opt-in to saved context; untrusted source text rendered safely; no automatic writes. |
| Media / PaperReader | caption toggle, transcript, source/license, page/section navigation; no autoplay audio; external paper link if full text unavailable. |
| Planner / Calendar | keyboard-friendly agenda alternative, timezone, fixed commitments, capacity, preview/confirm; conflicts and stale-plan states. |
| FileUpload / EvidenceItem | type/size hint, upload progress, retry/cancel, source/review status; sanitize URLs; private by default. |
| Toast / InlineAlert | status message announced without moving focus; error remains until resolved; toast not sole record; no timeout for crucial decisions. |
| Empty / Skeleton / Error | meaningful next action, same-layout skeleton, retry with correlation ID when helpful; no synthetic scores. |
| CommandPalette | Ctrl/Cmd+K, search permitted routes, arrow/Enter/Escape; no destructive direct execution. |
| FocusMode | explicit start/pause/reset/exit, timer based on elapsed timestamps, no mastery awarded for timer alone; avoid forced engagement. |

## 5. Accessibility and interaction acceptance
Target WCAG 2.2 AA; verify contrast (4.5:1 normal text, 3:1 large text and meaningful UI boundaries), keyboard navigation, visible focus, labels, focus order, screen-reader announcements, 200% zoom and reflow at 320 CSS px. The token contrast test is limited to selected pairs; full accessibility audit is pending. Use landmarks, skip link, one h1, semantic tables, aria-live=polite for progress, not every streaming token. Include captions/transcripts and accessible visualizer steps. Never rely on hover, red/green alone, or chart shape alone. Keep language clear, supportive and non-shaming. Respect reduced motion and OS theme; user theme choice overrides system preference and is persisted. Provide keyboard alternative for all drag interactions. Native OS/browser controls preferred unless custom behavior is justified.

## 6. Data and cross-cutting states
Every page needs loading, first-use empty, ready, partial data, recoverable failure, offline/stale, permission denied and not-found handling where applicable. Never show 0 as a replacement for unknown. For 401 preserve unsent non-sensitive drafts and require sign-in; 403 show permission message; 409 refresh/preview again; 422 field feedback; 429 show retry guidance and quota; 5xx retry with request ID. Follow API_GUIDE.md for exact error shape. For async operations show queued/running/succeeded/failed/cancelled and poll the owned job; server controls status. Use optimistic changes only for reversible tasks/bookmarks; revert on failure. Destructive or evidence-affecting operations require server confirmation. Use UTC timestamps + user timezone in UI, show date and timezone on deadlines. Label data freshness on opportunities and evidence reports. Don't log private prompts, code, tokens, or student data to analytics.

## 7. Engineering handoff
Suggested structure: app/(public), app/(student), app/(admin), app/(campus); components/ui primitives; components/domain learning/planner/coding/mentor/evidence; styles/tokens.css; lib/api generated from reviewed OpenAPI; lib/auth route checks; features/<domain> hooks and schemas; tests/a11y, tests/e2e. Server checks are authoritative. Build primitives via shadcn/Radix where suitable; Storybook can be adopted after core components exist. Tailwind mapping is proposed for v4; not compiled against a real Next project. Use CSS variables as source of truth and no duplicate colors in JSX. Keep demo fixtures separate from production data. Definition of done per component: keyboard + mobile + dark/light + empty/error/loading + tests + reviewed contrast. Per page: FR coverage, API contract alignment, authorization, responsive states and actual end-to-end behavior. No placeholder feature labeled as available in production.
