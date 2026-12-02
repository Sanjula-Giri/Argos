# Design system

The console is intentionally plain: this is an operator tool where legibility
and trust matter more than flourish. Tokens live in
`apps/console/app/globals.css`; no component defines its own hex colour.

## 1. Colour

| Token | Value | Use |
| --- | --- | --- |
| `--ink` | `#12161f` | Primary text |
| `--ink-muted` | `#5b6472` | Secondary text, labels, metadata |
| `--paper` | `#f7f5f0` | Page background |
| `--surface` | `#ffffff` | Cards, tables, inputs |
| `--line` | `#dcd8cf` | Borders and dividers |
| `--accent` | `#1d4ed8` | Links, primary action |
| `--accent-soft` | `#e8edfb` | Accent tint |
| `--allow` / `--allow-soft` | `#146c43` / `#e6f4ec` | Positive state (`proposed`, `posted`, `normal`) |
| `--deny` / `--deny-soft` | `#b42318` / `#fdecea` | Negative state (`rejected`, `failed`, `freeze`) |
| `--freeze` / `--freeze-soft` | `#8a4b00` / `#fdf1e0` | Attention (`watch`, frozen banner) |

Rules:

- Green means "recorded / allowed"; it is never used for a pending action.
- Red is reserved for denial, failure and freeze. Do not use it for
  destructive-looking decoration.
- `needs_review`, `frozen`, `rejected` and `failed` share the deny palette
  because all four mean "a human must look at this".
- Amounts and ids use `--font-mono`; prose uses `--font-sans`.

## 2. Typography

- Base: 15 px / 1.5, system sans stack (`--font-sans`).
- Wordmark: 14 px, uppercase, 0.08em tracking, weight 700.
- Card headings: 16 px, weight 600, margin below 8 px.
- Table headers: 12 px, uppercase, 0.06em tracking, muted colour.
- Mono: 13 px (`--font-mono`) for money, invoice numbers, transaction ids.

No font files are loaded; the system stack keeps the console fast and avoids a
third-party request.

## 3. Spacing and shape

| Token | Value |
| --- | --- |
| `--space-1` | 4 px |
| `--space-2` | 8 px |
| `--space-3` | 16 px |
| `--space-4` | 24 px |
| `--space-5` | 40 px |
| `--radius` | 10 px (8 px on buttons and inputs) |

Layout: `.shell` is 1040 px max width with 24 px padding. Cards stack with
16 px gaps. Grids use `repeat(auto-fit, minmax(200px, 1fr))`.

## 4. Components

- **Card** — white surface, 1 px line, 16 px padding. One topic per card.
- **Badge** — pill, 12 px uppercase, one per status. Status text is the
  literal run/control value, with `_` replaced by a space.
- **Banner** — full width inside the shell. `banner-error` for failures,
  `banner-freeze` for the frozen state. Errors state what happened and what to
  do next; they do not blame the user.
- **Button** — neutral by default; `primary` for the one forward action on a
  card (upload, continue); `danger` only for freeze (an intentional hard stop).
- **Table** — used for runs and approvals. Left aligned, 8 px cell padding,
  1 px row divider. The first column links to detail.
- **Empty state** — centred muted text with a next step.

## 5. Interaction and state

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
  `--deny-soft`, `--allow` on `--allow-soft`.
- Status is conveyed by text, never colour alone (badge text + table column).
- Forms use real `<label>` elements and native controls, so keyboard and
  screen-reader behaviour come for free.
- No focus outline is removed.
- Motion is limited to browser defaults; nothing flashes.

## 7. Do not

- Do not introduce a component library or Tailwind for a single screen.
- Do not add a sixth status colour; map new states onto the existing
  allow / attention / deny meanings.
- Do not show the session token, backend URL internals, or raw invoice text in
  the UI beyond the extracted fields and warnings.
