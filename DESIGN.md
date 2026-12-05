# MailPilot design system

A calm, neutral workspace for reading and organizing email. Color is used for
meaning (status, links, focus), not decoration. The tokens live in
`frontend/src/styles/globals.css` (CSS variables) and
`frontend/tailwind.config.ts` (Material Tailwind colors). Pages use the token
names, never raw values.

## Color

Neutral greys (zinc family) for everything structural, one near-black/white
primary for actions, and one blue accent. Dark mode uses near-black and dark
grey surfaces with no color tint.

| Token | Light | Dark | Role |
| --- | --- | --- | --- |
| `--canvas` | `#f6f6f7` | `#0b0b0c` | Page background |
| `--surface` | `#ffffff` | `#131315` | Cards, panels, sidebar, inputs |
| `--surface-soft` | `#f9f9fa` | `#18181b` | Nested areas, toolbars |
| `--surface-hover` | `#f2f2f4` | `#1f1f23` | Hover background, neutral icon tiles |
| `--surface-active` | `#e9e9ec` | `#28282d` | Selected navigation item and tab |
| `--ink` | `#18181b` | `#ededee` | Headings and primary text |
| `--ink-soft` | `#3f3f46` | `#c7c7cc` | Body text |
| `--muted` | `#6b6b74` | `#8e8e96` | Secondary text, labels (≥ 4.5:1 on surface) |
| `--subtle` | `#a1a1aa` | `#5c5c64` | Decorative only (arrows, dots) |
| `--line` / `--line-strong` | `#e6e6e9` / `#d6d6db` | `#242428` / `#323238` | Borders, dividers, input borders |
| `--primary` | `#18181b` | `#ededee` | Primary buttons (one per area), brand mark |
| `--accent` | `#2563eb` | `#6ea0ff` | Links, focus ring, progress, unread dot |
| `--green` | `#15803d` | `#4ade80` | Success, "yours", privacy |
| `--amber` | `#b45309` | `#fbbf24` | Needs attention, paused, remote images |
| `--rose` | `#be123c` | `#fb7185` | Errors, destructive actions, "needs action" |

Each status color has a `-soft` background for chips and banners. Charts use
`--chart-1` to `--chart-6`.

## Typography

System stack led by Inter (no web font is downloaded, so nothing leaves the
device). A dense app scale with a 14px body:

| Token | Size | Use |
| --- | --- | --- |
| `--text-2xs` | 11px | Counters, chips, section labels |
| `--text-xs` | 12px | Meta text, help text |
| `--text-sm` | 13px | Controls, lists, secondary body |
| `--text-base` | 14px | Body, email subjects, panel titles |
| `--text-lg` | 16px | Card and section headings |
| `--text-xl` | 20px | Dialog and detail titles |
| `--text-2xl` | 24px | Large numbers, mobile page titles |
| `--text-3xl` | 28px | Page titles |

Weights: 400 body, 500–550 controls, 600 headings, 650 page titles and key
numbers. Numbers use tabular figures. Line height 1.5 (1.2 for titles).

## Spacing and layout

4px base: 4, 8, 12, 16, 20, 24, 28, 32. Content width up to 1280px, side
gutter 32px (24px under 1180px, 16px on phones). Sidebar 248px; top bar 60px.

## Shape and depth

Radius: 6px (small controls), 8px (buttons, inputs), 12px (cards, panels),
16px (dialogs), full pills for chips and counters. Shadows are minimal:
`--shadow-sm` on cards in light mode only, `--shadow-pop` for dialogs and
toasts. Cards do not lift on hover; clickable cards change border and
background instead.

## Components

- **Buttons:** primary (filled `--primary`), secondary (surface with border),
  quiet link (`--accent` text), icon button (transparent, hover background).
  Disabled at 50% opacity. Focus is a 2px `--accent` outline.
- **Inputs and selects:** 36–40px tall, `--line-strong` border, accent border
  plus soft ring on focus.
- **Navigation:** grouped (Mail, Browse, Manage), active item on
  `--surface-active`, counts as quiet pills, live status card at the bottom.
- **Tabs:** underlined, active tab in `--ink` with a 2px underline.
- **Cards and panels:** `--surface`, 1px `--line` border, 12px radius.
- **Chips:** pills; category chip neutral-strong, entity chip accent, action
  chip amber.
- **Empty and loading states:** dashed border, one short sentence of what to
  do next.

## Icons and imagery

Lucide icons at 15–18px, 1.8 stroke. No illustrations or gradients. Icon
tiles use the neutral or status `-soft` colors.
