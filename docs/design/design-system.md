# Canonical design integration
Approved direction: **Digital Campus × Midnight Studio**. [Extracted design specification](reference/lockin_design_v1/DESIGN_SYSTEM.md) owns visual/component/responsive/accessibility detail; [prototype](../specifications/original/LockIn_UI_Prototype.html) remains unchanged. The archive's Reference_Prototype.html is byte-identical to it. New component/route details inside the handoff are source proposals, not implemented React components.

Preserve warm editorial light and calm technical dark; acid lime #D4F542, lavender #E0D9FF (dark semantic surface #353047), paper #F5F3ED, ivory #FFFEFA, ink #20211E and obsidian #131513. Keep semantic states and on-color aliases. Fonts: Space Grotesk headings, Geist body, Instrument Serif emphasis, JetBrains Mono code/metadata; missing fonts use declared fallbacks until license/provenance-reviewed assets. Existing starter Geist assets remain unchanged.

Scale 4/8/12/16/20/24/32/40/48/64px, radii 6/9/12px, restrained popover shadow, 120/200ms motion and reduced-motion support. Desktop >1100: 226px sidebar/65px topbar, 32px padding; tablet 801–1100: 200px sidebar/22px padding; ≤800 drawer/one column; ≤500 14–16px padding/57px topbar. Reading max 72ch, content max 1500px, 44px targets, 320px reflow. Full source rules remain linked above.

WCAG 2.2 AA is a target: 4.5:1 text, 3:1 large text/meaningful UI, keyboard, visible focus, labels, skip link, graph list alternative, calendar agenda, caption/transcript, no color-only state or private analytics. Each screen needs loading/empty/partial/error/offline/denied/not-found and retry states. Source QA is historical and limited, not a new accessibility certification.

## Differences requiring review
- PRD block 19 describes futuristic violet/magenta with light later; user's approved two-theme editorial direction takes precedence. Preserve source brand logo separately.
- Primary PNG is a black-background gradient lock-L/wordmark. Prototype/screenshot compact flat lock badge is explicitly experimental; no approved compact vector asset supplied.
- Light preview shows 1/4 tasks complete; dark shows 2/4 with recursion also checked. These are demo-state differences, not mastery measurements. Both show sample 76/100 and static mentor context.
- Gallery covers reusable patterns; page specification documents 40 families, not 40 finished mockups. Prototype navigation is a subset with static sample data/local interactions and no backend.
- Prototype fonts are fallback stacks; gallery/tokens specify font families but embed no licensed fonts. Screenshot typography cannot establish actual font asset availability.
- Prototype uses body.dark and prototype-specific colors; canonical tokens use data-theme selectors/semantic aliases and revised contrast colors. Do not copy prototype CSS into production unchanged.

No application redesign, component implementation, font download or prototype execution was performed. See [screen registry](screen-registry.md), [components](component-registry.md) and DEC-002/010.
