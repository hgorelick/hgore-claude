# EP Viz page recipe

The page shape, what feeds each section, and the ledger that keeps it honest. `assets/page-template.html` is the starting file; this document says what goes into it.

## Page shape

One long page: a hero with the plan's counts, a sticky section list, the sections below in this order, a footer naming the files it was drawn from and the date. Sections marked **always** ship on every run. Sections marked **when** ship only when their trigger holds for this plan.

| Section | Ships | Trigger |
|---|---|---|
| Hero | always | — |
| What users see (journey) | when | the plan adds or changes a screen, tab, control, or landing |
| How it works (architecture) | when | the plan touches two or more of: app, server, database, an external service |
| Lifecycle (state diagram) | when | the plan carries a lifecycle or state table, or a record with named states |
| Side-by-side (today vs plan) | when | the plan adds a mode to, or changes the behavior of, an existing screen or call |
| Flow diagrams (transaction, branch) | when | the plan describes a multi-step server procedure with a branch, or a transaction with more than one write |
| Two paths (lanes) | when | the plan has two or more ways a flow ends (finish vs skip, accept vs dismiss) |
| Plan vs app today | always | — (shows "agrees everywhere checked" when the ledger has no `disagree` row) |
| Build order (chunk graph + detail) | always | — |
| Goal coverage (matrix) | always | — |
| Rules the tests enforce (invariants) | always | — |
| Shipping it (rollout) | always | — |
| Tradeoffs and scope | always | — |

Put "Plan vs app today" before Build order so the director meets the findings before the mechanics. When it has no cards, it is one short paragraph, not a section of its own: fold the line into the journey section's caption, or into the hero when there is no journey.

## What feeds each section

| Section | Plan and brief sources | Code sources |
|---|---|---|
| Hero | the plan's title, issue and PR numbers from the header, counts: brief Goals, chunks in the Chunk index, waves in its Wave column, migrations and flags from the Rollout plan, `disagree` rows from the ledger | — |
| What users see | brief § User-facing changes and § Goals for the sequence; plan § Architecture summary for what each step opens; decisions for the chosen direction | the navigation layout for the real tab names and order; each named screen for its real title and controls; the handler behind each depicted tap |
| How it works | plan § Architecture summary for every box and arrow; § Chunk index for which boxes are new and which change | the files the plan names, to confirm each "existing, changed" box exists and does what the plan says it does today |
| Lifecycle | the plan's lifecycle or state table, verbatim states and transitions; § Decisions closure for who sets each state | the code that reads or writes the state today, if any |
| Side-by-side | plan § Architecture summary and § Decisions closure for the plan column | the screen or resolver for the "today" column, read in this run. Every "today" cell cites a file in the ledger |
| Flow diagrams | plan § Architecture summary and § Invariants for the steps and the branch | the function the plan extends, for the existing steps |
| Two paths | plan § Architecture summary, § Invariants, and the events in § Decisions closure | — |
| Plan vs app today | the ledger's `disagree` rows | the files those rows cite |
| Build order | plan § Chunk index (slug, one-line intent, intent kind, wave, code deps, and any `<plan>/slug` ref as an external dependency); § Brief mapping for each chunk's Goals | — |
| Goal coverage | plan § Brief mapping → Goals table (Goal → chunks → verified by); the brief's Goal titles for the short labels | — |
| Rules the tests enforce | plan § Invariants: one card per invariant with its one-line statement, its falsifier as "Fails if", and its enforcing chunk | — |
| Shipping it | plan § Rollout plan and § Manual gates, in apply order; flag the migration step | — |
| Tradeoffs and scope | plan § Risks / unknowns and § Threat model residual risks for "Accepted"; plan § Out of scope and brief § Scope for "Not building" | — |

## Fact ledger

A markdown table kept beside the HTML in the scratchpad, never in the project. One row per user-facing behavior the page depicts. Write it before composing and finish it before committing.

```
| Behavior on the page | Where on the page | Plan source | Code source | Status |
|---|---|---|---|---|
| Tapping a search result opens the item's detail page | side-by-side, "today" column | — | app/(tabs)/search/index.tsx → onPress | code |
| In rankable-only mode a tapped result starts ranking | side-by-side, plan column | § Architecture summary | — | plan |
| The tab bar has five tabs: Home, Lists, Search, Inbox, Me | journey, tour group | brief § Goals (tour) | app/(tabs)/_layout.tsx | agree |
| The ranking flow shows a comparison step on a first ranking | journey, guided group | plan § Scope enforcement (no comparison on a first ranking) | app/ranking/flow.tsx → first item skips comparison | agree |
```

Statuses:

- `plan` — new behavior the code does not have yet. Drawn in the "new" style.
- `code` — current behavior the page shows for contrast. Drawn in the "existing" style.
- `agree` — the plan describes current behavior and the code matches.
- `disagree` — the plan describes current behavior and the code contradicts it, or the plan relies on a screen, control, route, or call that does not exist. Drawn in the plan's version, flagged in place, and given a card.

A behavior with no plan source and no code source has no row and is not drawn.

Reading the code: start from the files the plan's Architecture summary and Chunk index name. For an Expo Router app the tab bar is `app/(tabs)/_layout.tsx` and each route group holds its screens; for other routers, the equivalent layout file. For every tap the page depicts, read the handler, not the component name. For every "existing" box in the architecture diagram, confirm the file exists and read enough to state what it does today in one line.

## The disagreement marker

In place: the template's `.flag` chip ("differs from the app today") inside the table cell, lane item, or diagram caption, and the `b-flag` stroke on an SVG box. In the section: one `.conflict` card per row with four lines — where on the page, what the plan says (quoted or closely paraphrased, with its section), what the app does today (with the file), and which chunk the difference lands in. The hero's fact row carries the count.

Do not add an opinion, a fix, or a recommendation to the card. The director reads it and decides.

## Template data

`assets/page-template.html` renders Build order, Goal coverage, the detail panel, and the disagreement cards from four arrays in its script. Fill them; do not hand-draw those sections.

```js
const LAYERS = { server: {label, color}, app: {...}, both: {...}, docs: {...}, tests: {...} };
// Add or rename layers to match the plan. Each chunk names one.

const GOALS = [ { id, short, text } ];
// One per brief Goal, in brief order. `short` is three or four words for the matrix row; `text` is the Goal's bold title.

const CHUNKS = [ { slug, name, layer, deps, goals, what, wave?, row?, external?, verifies?, note? } ];
// One per Chunk index row, in index order, plus one per external dependency the Dependency graph names.
// deps: the in-plan slugs in the Code deps column, with `*` expanded to every other chunk. A `<plan>/slug` ref becomes an external entry.
// goals: GOAL ids from the Brief mapping Goals table; [] when the chunk is infrastructure or hardening.
// what: two or three plain sentences from the Chunk index intent, written for the director.
// wave: the chunk's Wave cell from the Chunk index, verbatim (`1`, `2b`).
// external: the other feature's name, for a dependency planned elsewhere. Drawn dashed, not counted.
// verifies: true for the acceptance chunk; the matrix draws rings on every Goal for it.
// note: one line shown under the description, for a chunk with a migration or a manual gate.

const CONFLICTS = [ { where, plan, app, source, chunks } ];
// One per `disagree` ledger row. `source` is the file; `chunks` the slugs the difference lands in.
```

Waves come from each chunk's `wave`, ordered by number then letter, and rows are list order within a wave. The graph draws a transitive reduction of the dependency edges, so an edge already implied by a longer path is not drawn; the detail panel still lists every dependency.

## Drawing the hand-made diagrams

The journey, architecture, lifecycle, and flow diagrams are inline SVG written for this plan. Use the template's shared classes so every diagram reads the same way: `b-new` for a box the plan adds, `b-chg` for an existing box the plan changes, `b-grp` for a dashed group, `b-rgn` for a background region, `b-flag` on any box with a `disagree` row, `ln` / `ln-a` / `ln-d` for plain, accent, and dashed lines, `s-t` / `s-s` / `s-l` / `s-h` for title, sub, label, and heading text. Accent arrows mean the one transition that matters in that diagram (the write that sets the state, the path that ends the flow). Say what the accent means in the legend under each diagram.

Every diagram has a `role="img"` and an `aria-label` that tells the whole diagram in one sentence, and a figcaption that says the one thing the picture cannot: an exception, a case it leaves out, or where a word on it comes from.

Each diagram sits in `.diagram.scroll-x` so it can be wider than a phone without scrolling the page.

## Copy

Write for the director. Name things as the user sees them: tabs, screens, buttons, the words on screen. Quote on-screen copy exactly as the plan or code has it. A chunk's description is what it does for the user and what it unblocks, in two or three sentences. A rule card says the rule in one line and "Fails if" in one line. Numbers in prose come from the plan; the page never spells a threshold the plan names as a rule.

## The page file

`<plan-root>/engineering-plan.html`, committed beside the plan. The file is its own record: its tokens carry the look between runs, and its `CONFLICTS` array is the last run's findings. The footer names the files the page was drawn from and the date, so a reader can tell when it was last drawn.
