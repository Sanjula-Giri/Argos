# Design system

The console is an operator tool: legibility and trust come before flourish, but
it is also the surface a finance team actually works in, so it is built as an
application - a persistent header, a page title block, and content organised
into cards rather than a column of boxes.

Tokens live in `apps/console/app/globals.css`; no component defines its own hex
colour.

## 1. Colour

| Token | Value | Use |
| --- | --- | --- |
| `--ink` | `#14171f` | Primary text |
| `--ink-strong` | `#0b0e14` | Headline figures (amounts) |
| `--ink-muted` | `#5f6773` | Secondary text, labels, metadata |
| `--ink-faint` | `#8a919c` | Table headers, eyebrows, timestamps |
| `--paper` | `#f5f4f0` | Page background |
| `--paper-tint` | `#ece9e1` | Ghost-button hover, neutral fill |
| `--surface` | `#ffffff` | Cards, tables, inputs, header |
| `--surface-sunken` | `#faf9f6` | Dropzone, decision panels, row hover |
| `--accent-wash` | `#f7f9ff` | Dropzone hover/focus tint |
| `--line` | `#e3dfd5` | Borders and dividers |
| `--line-strong` | `#cfc9bb` | Inputs and neutral buttons |
| `--accent` / `--accent-strong` / `--accent-soft` | `#1d4ed8` / `#1640b0` / `#e8eefc` | Links, primary action, pending state |
| `--allow` / `--allow-soft` | `#146c43` / `#e4f3ea` | Recorded / allowed (`posted`, `normal`) |
| `--deny` / `--deny-soft` | `#b42318` / `#fdeceb` | Refused or stopped (`rejected`, `failed`, `frozen`, `freeze`) |
| `--freeze` / `--freeze-soft` | `#8a4b00` / `#fdf0df` | Attention (`needs_review`, `watch`, unreachable control plane) |

Rules:

- Green means "recorded / allowed". It is never used for a pending action -
  `proposed` is accent blue, not green.
- Red is reserved for denial, failure and freeze. Do not use it for
  destructive-looking decoration.
- `needs_review`, `watch` and an unreachable control plane share the attention
  palette: all three mean "a human must look at this".
- Status badges carry a dot plus their text, so status never depends on colour
  alone.
- Amounts, ids and account codes use `--font-mono`; prose uses `--font-sans`.

## 2. Typography

- Base: 15 px / 1.55, system sans stack (`--font-sans`).
- Page title: 26 px (22 px under 620 px), weight 650, -0.015em tracking.
- Eyebrow above the title: 11.5 px, uppercase, 0.12em tracking, `--ink-faint`.
- Wordmark: 14 px, uppercase, 0.1em tracking, weight 700; a 11.5 px muted
  subtitle sits under it and is hidden below 620 px.
- Card headings: 15 px, weight 650.
- Table headers: 11 px, uppercase, 0.09em tracking, `--ink-faint`.
- Mono: 12.5 px (`--font-mono`) for money, invoice numbers, ids, filenames.
- Summary amount: 24 px mono, weight 600.

No font files are loaded; the system stack keeps the console fast and avoids a
third-party request.

## 3. Spacing, shape and elevation

| Token | Value |
| --- | --- |
| `--space-1` | 4 px |
| `--space-2` | 8 px |
| `--space-3` | 16 px |
| `--space-4` | 24 px |
| `--space-5` | 40 px |
| `--radius` | 14 px (cards, dropzone, decision panels) |
| `--radius-sm` | 9 px (buttons, inputs, banners) |
| `--radius-pill` | 999 px (badges, role chip) |

- `--shadow-1` is a 1 px ambient shadow on cards and the kill-switch strip.
- `--shadow-2` is reserved for the sign-in card.
- `--ring` is the focus ring: `0 0 0 3px rgba(29, 78, 216, .22)`.

Layout: `.shell` is 1120 px max width, 32 px top padding, 72 px bottom. The
header is full bleed and sticky; its inner row shares the 1120 px width. Cards
stack with 16 px gaps. Grids use `repeat(auto-fit, minmax(190px, 1fr))`.

## 4. Components

- **App bar** — sticky, translucent white with a blur, 1 px bottom line. Brand
  mark (30 px accent tile with `A`), wordmark + subtitle, then the session
  cluster: role chip (dot + "Signed in as <role>") and a ghost Sign out button.
  It renders once in the root layout, so every page shares it.
- **Page header** — eyebrow, page title, one-sentence description, optional
  status badge on the right. Every page opens with one.
- **Card** — white surface, 1 px line, 20 px padding, 14 px radius, ambient
  shadow. `.card-head` pairs a title with a small right-hand caption (limits,
  counts, state).
- **Badge** — pill with a dot, 11.5 px uppercase, one per status.
- **Banner** — 3 px coloured left border plus tint. `banner-error` for
  failures, `banner-warn` for "needs a human look", `banner-freeze` for the
  frozen state. Copy states what happened and what to do next.
- **Button** — neutral by default; `primary` for the one forward action on a
  card (upload, continue, approve); `danger` only for reject and freeze;
  `ghost` in the app bar. 38 px tall, 9 px radius.
- **Table** — used for runs and the proposed entry. 11 px uppercase headers,
  10/12 px cells, 1 px row dividers, row hover, no divider under the last row.
  Money columns are right aligned with tabular figures (`.num`). Below 620 px
  the queue (`.queue`) drops its vendor, ledger and created columns and repeats
  the vendor under the invoice number (`.cell-sub`), so the status pill is
  never clipped; the ledger id and timestamp stay on the run page. Invoice
  numbers never break mid-token (`.cell-invoice`). Under 380 px the type and
  cell padding tighten again to keep the same four columns.
- **Kill-switch strip** — a single row with a coloured left edge, the mode badge
  and its description, and the admin controls at the right.
- **Dropzone** — dashed 1.5 px border on a sunken surface; tints accent on hover
  and focus-within. Contains the native file input and the primary button.
- **Timeline** — the agent steps. A 9 px status dot per step on a 1 px rail,
  the node name in mono, the step status in small caps, the duration right
  aligned, and the step detail underneath.
- **Key/value summary** — the right-hand column of the run detail: vendor,
  invoice, file, run id, ledger entry, trace, approval chips. It is sticky
  above 940 px. Rows pair label and value on one line; ids and long values
  (`.kv-stacked`) put the value under its label so they do not wrap mid-token.
- **Empty state** — centred strong line plus a next step.

## 5. Interaction and state

- The run detail is a two-column layout above 940 px (content + sticky summary)
  and one column below it; the decision forms go two-up above 780 px and stack
  below that.
- Card heads sit title-left, caption-right, and stack the caption under the
  title below 620 px. Buttons never wrap their label; below 480 px the app bar
  drops the "Signed in as" prefix and keeps the role chip.
- Freeze requires a reason (min 3 characters) and is visually the loudest
  action; resume is a normal button.
- Disabled buttons show the state already in effect (e.g. Resume is disabled
  while `normal`).
- Every mutation redirects with either the updated data or a readable error
  query parameter; the UI never shows a success state before the server has
  confirmed it.
- Loading is server-rendered; no skeleton screens in Phase 0.

## 6. Accessibility

- Text on surfaces meets at least 4.5:1: `--ink` on white, `--deny` on
  `--deny-soft`, `--allow` on `--allow-soft`, `--freeze` on `--freeze-soft`.
- Status is conveyed by text and a dot, never colour alone.
- Forms use real `<label>` elements and native controls, so keyboard and
  screen-reader behaviour come for free.
- Focus is never removed: interactive elements take the `--ring` shadow on
  `:focus-visible`.
- Motion is limited to colour transitions and a 1 px press translate; nothing
  animates on load and nothing flashes.
- Decorative marks (brand tile, role dot, timeline dots) are `aria-hidden`.

## 7. Do not

- Do not introduce a component library or Tailwind for a single screen.
- Do not add a sixth status colour; map new states onto the existing
  accent / allow / attention / deny meanings.
- Do not show the session token, backend URL internals, or raw invoice text in
  the UI beyond the extracted fields and warnings.
- Do not put layout polish in `style=` attributes; add a class in
  `globals.css` so the token rules above stay enforceable.
