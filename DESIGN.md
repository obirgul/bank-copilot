# DESIGN.md — multi-agent-bank-assistant web UI

Read this before any change under `frontend/`. The goal: a calm, trustworthy retail-banking
assistant that does not look like a generic AI chat template. All data is fictional.

## Subject and audience
- Product: chat assistant for retail-bank customers (balances, cards, transactions, FAQ).
- Audience: ordinary bank customers, mostly Turkish-speaking; some English. Not tech people.
- Primary job of the screen: get a correct answer fast, and make every *action* (e.g. freezing a
  card) feel deliberate and safe.
- Tone: quiet, precise, reassuring. Closer to a good bank statement than to a startup landing page.

## Constraints (decisions already made)
- Stack: Vite + React + TS, **plain CSS with CSS variables in `frontend/src/styles.css`**. No UI kit
  and no Tailwind unless the owner decides otherwise. Do not add dependencies without asking.
- Fonts must fully support Turkish (ı İ ğ Ğ ş Ş ç Ç ö Ö ü Ü). Check with a Turkish sample
  sentence before choosing. Self-host fonts (no external CDN).
- Existing tokens in `:root` (`--bg`, `--surface`, `--accent`, ...) are the source of truth.
  Change values there; never hard-code colours or sizes in components.

## Visual direction
- **Colour:** one accent colour on neutral surfaces (60 / 30 / 10: neutral / surface / accent).
  Keep the current blue family unless asked; semantic colours only for state:
  danger = card frozen / error, warn = needs confirmation, success = done.
- **Type:** one family, maybe two if clearly distinct. Candidate: IBM Plex Sans (+ Plex Mono for
  IDs and last4). Amounts, balances and dates use **tabular numerals**
  (`font-variant-numeric: tabular-nums`) and are right-aligned in lists.
- **Layout:** sidebar (history) + one conversation column, comfortable measure (~70ch max for
  messages). Generous, consistent spacing from a 4px scale. Radius: one value for surfaces,
  one smaller for controls.
- **Depth:** borders and subtle surface tone, not heavy shadows.
- **Money:** always formatted by `format.ts` (locale-aware, currency code visible). Never raw floats.

## Components to get right
- **Message bubbles:** assistant = plain surface with border, user = accent. No avatars with
  gradients, no "sparkle" icons.
- **Action confirmation:** (freeze card, future actions) must be visually distinct from normal
  replies: states what will happen, which card (last4), with explicit Confirm / Cancel buttons.
- **Tool trace / details (`MessageDetails`):** secondary and collapsed by default; monospace; readable.
- **Feedback bar:** unobtrusive, appears on hover/focus, keyboard reachable.
- **Empty / loading / error states:** every screen has all three, written in the product's voice.

## Never (AI-slop blocklist)
- Purple/pink/blue gradients, glow effects, glassmorphism.
- Emoji used as icons or headings; rocket/lightbulb/sparkle motifs.
- Cards nested inside cards; three identical rounded cards in a row as a layout default.
- Centered hero + floating pill badge + big-number-with-gradient layouts.
- Fake testimonials, lorem ipsum, invented metrics.
- Decorative animation. Motion only to show state change, < 200 ms, honour `prefers-reduced-motion`.

## Accessibility (banking baseline)
- Contrast WCAG AA minimum for text and controls; visible focus ring on every interactive element.
- Fully keyboard operable; chat log is an `aria-live` region; buttons are real `<button>`s.
- Touch targets >= 40px; works from 360px wide up.

## Workflow for UI changes
1. Invoke the `frontend-design` skill first.
2. Make the change using existing tokens; add a token before adding a one-off value.
3. Use the Playwright MCP: open the running UI (`make dev` -> Vite), take screenshots at 1280px
   and 390px wide, and compare against this file. Fix, then re-check.
4. Run `npm run typecheck`, `npm run lint` and `npm run build` in `frontend/`.
