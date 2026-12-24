# Sobreplano design rules

The site uses the Estatery UI kit (DhuhaCreative, UI8) as is. It changes only what it must: AA contrast, content the kit would have us invent, and the logo, which the license does not cover. Where the kit decides, the kit wins. The rules of the curated frontend proposal (§3) apply only where the kit says nothing.

The rules marked **(checked)** fail CI through `pnpm rules` (`scripts/check-design-rules.mjs`), `pnpm test` (contrast) or `pnpm tokens` (generated CSS). The others are checked in review, with the Playwright captures beside the kit screen.

## Rules

1. **One font.** Plus Jakarta Sans variable, served by the site (`@fontsource-variable/plus-jakarta-sans`). No Google Fonts calls. Its space is narrow (0.17 em), so the body adds `word-spacing: 0.05em`. **(checked:** no other families, no `font-serif` or `font-mono`, no Inter, Roboto, Poppins, Montserrat or Playfair**)**
2. **Prices.** Color `text-text-price` (the kit purple), styles `text-price-lg` and `text-price` (800, tracking −1 px). Proportional figures on cards; `tabular-nums` in tables and wherever figures line up in a column.
3. **Radii, borders, shadows.** Radii only from the scale: `rounded-sm` 4, `rounded-md` 8, `rounded-lg` 16, `rounded-full`. The segmented control item uses 6 (8 minus the inset, see `components/ui/tabs.tsx`). Borders are 1.5 px, and 2 px on inputs and outline buttons. Shadows only `shadow-sm` and `shadow-float`. **(checked)**
4. **Colors only from the tokens.** Action `#685DE8`, with `#5245ED` for hover and for text on lavender; the dark button is `#100A55`. The price change goes in the kit's purple badge (the POPULAR shape), never in green or red. **(checked:** no Tailwind default palette, no loose hex, `rgb()`, `hsl()` or `oklch()`**)**
5. **Nothing invented.** No cards inside cards and no 01/02/03 numbering. The kit badge shows only the price change, never "Popular". No testimonials, ratings, or figures that do not come from the data.
6. **Honest "desde".** The "desde" price never appears without its unit type, its date, and the notice of what it may not include.
7. **Errors and empty states.** Errors give the cause and a way out, without apologies. Empty states offer an action.
8. **Motion** lasts 120 to 400 ms (`duration-(--duration-fast)`, `--duration-base`, `--duration-slow`), with no bounce, and is off under `prefers-reduced-motion` (`motion-reduce:transition-none`, `motion-safe:`). That is why the skeleton (`components/ui/skeleton.tsx`) does not pulse. Two loops are allowed, each showing that something is on its way: the advisor's waiting animation (SPEC 11e, below), and the beat of a developer's image while it loads (`media-pulse`, SPEC 14), which stops when the image arrives or fails. Every pulse on a page beats together. Under reduced motion both hold still.
9. **Language.** Colombian Spanish, addressing the reader as **tú**, never mixed with "usted".
10. **Gradient text.** The only gradient text is the second part of the home title, with the `headline-gradient` tokens.
11. **Known exception: the input border.** The kit's input border (`#E0DEF7`, `border-border-input`) reaches only 1.32:1 on white, under the 3:1 that WCAG 1.4.11 asks of a component boundary. It is kept, but every input has a visible label, a lavender fill and a `#685DE8` focus ring (4.86:1).

## Tokens

- **Source:** `tokens/sobreplano.tokens.json`, in DTCG format. It is the draft reviewed on 24 Nov, with no value changes.
- **Generated:** `src/styles/tokens.css`, written by `pnpm tokens`. Never edit it by hand: CI regenerates it and fails on any diff.
- **Contrast:** `tokens/contrast-pairs.json` lists the pairs that must pass AA. `tests/unit/contrast.test.ts` asks 4.5:1 of text and 3:1 of large text, non-text and focus.

Tailwind's default palette, radii, shadows, font weights and sizes are reset, so classes such as `bg-indigo-600`, `rounded-xl` or `font-semibold` generate nothing.

| Need | Use |
| --- | --- |
| Semantic color | `bg-bg-subtle`, `text-text-secondary`, `border-border`, `bg-action`, `hover:bg-action-hover`, `bg-change-bg`, ... (every `color.*` token outside `primitive`, with `default` dropped) |
| shadcn colors | `bg-primary`, `text-muted-foreground`, `ring-ring`, ... (they point at the semantic tokens) |
| Text style | `text-display`, `text-h1` to `text-h3`, `text-title`, `text-body-lg`, `text-body`, `text-body-sm`, `text-caption`, `text-label`, `text-price-lg`, `text-price`, `text-price-pill` (size, line height, tracking and weight together) |
| Weight | `font-regular`, `font-medium`, `font-bold`, `font-extrabold` |
| Spacing | Tailwind's numbers, on a 4 px base (`p-6` = 24 px) |
| Border width | `border-(length:--border-width-default)` 1.5 px, `border-(length:--border-width-strong)` 2 px |
| Sizes | `h-(--size-control-md)`, `max-w-(--size-container)`, `h-(--size-nav)`, ... |
| Motion | `duration-(--duration-fast)`, `ease-out`, `ease-in-out` |

Join classes with `cn` from `@/lib/utils`, never from `cn` directly. The plain one does not know the token names: it reads `text-price-lg` as a color and drops it next to `text-text-price`.

## Components

- **shadcn/ui** components live in `src/components/ui/`. They are copied code, reviewed once when added and adjusted to the kit's measurements. `pnpm rules` skips them, because they use semantic classes (`bg-primary`). Added so far:
  - `button`: kit heights 40/48/56, plus `dark`, `outline`, `soft` and `danger` variants (`danger` is the kit's *Delete Account*: white, red border and text);
  - `tabs`: the segmented control, and the underlined tabs as variant `line`;
  - `table`: the kit's price history table;
  - `skeleton`: no pulse;
  - `chart`: trimmed to the container and the tooltip. shadcn's `ChartStyle` injects a `<style>` element at run time, which the CSP blocks, so series colors go in through the `style` prop instead;
  - `popover`: the kit's dropdowns, always non-modal (a modal Radix popover locks the scroll with an injected `<style>`);
  - `slider`: 4 px lavender track, action range, white 24 px thumbs with a 2 px action border; each thumb has its own name and value text;
  - `checkbox`: drawn in the action color even unchecked, since the lavender input border falls under 3:1;
  - `switch`: the kit's Toggle on a native `role="switch"` button (SPEC 11c);
  - `sheet` and `select`: shadcn's shape on the native `<dialog>` and `<select>`, not Radix Dialog and Select, which inject `<style>` elements the CSP blocks;
  - `dialog`: a centered window on the native `<dialog>` (SPEC 17a, below);
  - `native-checkbox`: the permissions of `legal/`, drawn like `checkbox`.
- **No dark variants** (`dark:`) for now. The site has no dark mode, and those classes would half-apply on dark systems.
- **Focus** is a solid 2 px `outline-ring`, offset by 2. A ring at 50 % alpha would fall under 3:1. Hide the resting outline with `outline-hidden`, never `outline-none`: in Tailwind v4 `outline-none` sets `--tw-outline-style: none`, which `focus-visible:outline-2` inherits, so the focus never shows.

## Search and map (SPEC 11b)

From the kit's *Search Result (Map v2)*, *Search Result - Filter (Map v2)*, *Search Result (Swipe Up)* and *Search Map v2*.

- **Layout.** From 1024 px the map is a 16-radius card at the left (sticky, 32 below the nav, 48 from the edge) and the list the right column (736 wide from 1280 px, cards two by two). Below 1024 px the list and the map take turns.
- **Quick filters.** 48 high, 1.5 px `border-input`, 8 radius, `text-body-sm` in `text-muted`, with the kit's lavender circle and chevron. With a value: `action-soft` fill, `action` border, bold `action-soft-text`. Each opens a popover that applies at once.
- **Chips.** One per active filter, `rounded-full` `action-soft` with a close icon; the button's name is "Quitar filtro: …".
- **Price pill.** White (`map-pill`), `rounded-full`, `text-price-pill` in `map-pill-text`, 2 px transparent border; `action` border on hover, focus or when its card is pointed; `map-pill-selected` fill with white text when chosen. Text: "$ 289 M +9,8 %", or "Sin precio". Its name starts with that text (WCAG 2.5.3): "Torre, $ 289 M +9,8 %: desde $ 289.000.000, subió 9,8 %".
- **Group.** A 44 px `action-dark` circle with a white border and the count in `text-label`; a click zooms in until the pills part.
- **Floating card.** The large project card over the map, bottom left (above the bar on phones), with a round close button; it takes the focus, and Esc gives it back to the pill.
- **Map controls.** The zoom is the kit's 40 × 80 white box with `shadow-float`; "N proyectos en esta zona del mapa" and "Buscar al mover el mapa" sit in a white box at the top left. The attribution is always expanded, in the site's caption style.
- **Card photos** (SPEC 14). On the listing a card with several photos shows dots at the bottom center of its image (6 px, `bg-surface`, the current one opaque, the rest at 60 %) and, on hover or keyboard focus, two round 32 px white arrows with a 1 px `border` and `shadow-sm` at its sides: the kit's `chevron-left-outline`, turned 180° for the right one, since the kit has no right chevron. The photos fade into each other in `--duration-base`; under reduced motion they switch at once. On a touch screen there are no arrows: a swipe changes the photo.
- **"Ver mapa".** The kit's dark button (`action-dark`, `map-outline` icon), floating at the bottom center of the list below 1024 px. The phone's map view ends in a white bar with "N proyectos en esta zona" and a dark "Ver lista".

## Advisor (SPEC 11c)

From the kit's *Message*, *Message - Empty State* and, on phones, *Message* and *Message - Details*.

- **Layout.** From 1024 px: conversations at the left (351 from 1280 px), the thread in the middle on `bg-subtle` in a 16-radius box, the project at the right (323). The page is as wide as the kit's screen (1440), wider than the site's container, so the thread has room. Below 1024 px the thread takes the screen and the other two open as sheets from its top bar.
- **Bubbles.** The person's: `border-input` fill (the kit's `#E0DEF7`), radius 8 with the bottom-right corner square. The advisor's: white, 1.5 px `border-input`, the top-left corner square, beside a 48 px `bg-selected` circle with the message icon (no photo). Under each: the time and, for answers, the summary of the steps ("Buscó proyectos · Comparó proyectos"), their visible source.
- **Steps.** While a reply runs: "Pensando…", then one line per tool, running or done with a check. The line in progress carries the orbit and the shimmer (below); a step running behind the newest one keeps a still action dot.
- **Sale labels** (SPEC 16). "Lanzamiento" and "Vendido" are a small `action-soft` label with bold `caption` text, under the name; never over the photo, where the kit puts only the price change. A project's own "desde" looks like any other price, with "precio del proyecto" where the unit type's name goes.
- **WhatsApp button** (SPEC 16). The kit's outline button with its message icon, between the developer's site and the advisor. No WhatsApp green nor logo: one accent color.
- **Small card.** `ProjectCard size="sm"`, after the link card inside the kit's bubble: white, radius 8, a 48 px lavender square with the properties icon, then name, "desde" with its change, unit type and day (rule 6), and place. Only for projects in the build's catalog.
- **Right panel.** The project in context: image, name, place, the "desde" unit type's features, rows (desde, change, developer) and the soft "Ver ficha del proyecto". Without one, the small cards of the projects the conversation named.
- **Composer.** The kit's white box: one line that grows to 160 px, the count at the left and "Enviar" (40 high, `send-bold` icon) at the right. Under it, always, the notice "Respondo con los precios que publican las constructoras. No es asesoría financiera ni una oferta." with the link to the terms, then the data notice of `legal/notices/advisor_chat/` with the link to the policy (SPEC 15b).
- **Subsidy profile** (SPEC 15b). Under the notices, after the box so the suggestions stay just before it for the keyboard: the soft "Personalizar con mi perfil de subsidio" or, with a permission in force, the switch "Responder sin mi perfil" and a ghost "Mi perfil". Both screens open in the side `Sheet`: the notice from `legal/` with two native checkboxes drawn like `ui/checkbox`, unchecked, then the two native selects, disabled until both are checked. An answer that used the profile says "Usé tu perfil: …" in bold `action-soft-text` under its time. The policy's tables scroll inside a focusable box, never the page.
- **Switch.** The kit's Toggle (`components/ui/switch.tsx`, a native `role="switch"`, not Radix, whose hidden input carries a style attribute the CSP blocks). Off, the thumb is in the action color, since the white one on the lavender track would fall under 3:1.
- **Errors.** In a white box with `role="alert"`, with the cause and a way out (rule 7): retry, the search, or a new conversation.

## Accounts (SPEC 17a)

From the kit's *Login*, *Sign Up*, *Settings - Profile*, *Settings - My Account* and *Message*. The approved mockup is linked in the spec, with the table of what was changed and why.

- **Window** (`ui/dialog.tsx`). The kit has no modals: 448 wide with 48 of padding, so its column is as wide as the kit's *Login*; radius 16, `shadow-float`, over `bg-night` at 40 %, so the page stays in sight. On a phone it takes the whole screen, with a 72 px bar holding the brand and the close button, and the title centered. A click outside does not close it: that would lose what was typed. Esc does.
- **Fields.** `TextInput`: label above, 48 high, lavender fill. The code is one field, 56 high, `text-h3` with 6 px between digits.
- **Notice.** The text of `legal/` in a 270 px box that scrolls and takes the focus, then its two checkboxes, unchecked. The button stays off until both are checked.
- **Google's button** is a known exception to the kit: Google draws it in an iframe, so its logo is always the official one, never redrawn, recolored nor kept here. It cannot be matched whole: outline, large, rectangular, centered, "Continuar con Google". Its box is as high as the button and keeps Google's stand-in invisible (the CSP blocks its styles).
- **Header.** Without a session, "Ingresar" (`outline`) at the left of "Ver proyectos", which stays the main one; on a phone, inside the menu. With one, the kit's user control replaces both: circle with the initial, name and arrow; on a phone, circle and arrow (under 360 px, the circle alone). No bell: there are no notifications.
- **`/cuenta/`.** Lavender page; tabs at the left with a 3 px action bar, underlined on a phone; one white card, up to 628, its sections split by lines. No avatar, phone nor password: we do not ask for them.
- **Invitation in the advisor.** The white box of its errors, with a main button and a soft one. It says "desde esta conexión": several people may share an IP, and the text must not blame who did not ask.

## Follow and alerts (SPEC 17b)

From the kit's *Favorited Properties*, *Settings - Notifications* and *Notification*. The approved mockup and the table of changes are in the spec.

- **Heart** (`follow/FollowButton.tsx`). White 48 px circle with a border, at the right of the price, never over the photo. Purple outline when not followed, filled with `follow-on` (`#F06565`, the kit's red, 3.11:1 on white) when followed. That red is only for the heart: a price change stays purple (rule 4). Its name does not change ("Seguir Velvet"); `aria-pressed` says the state.
- **"Desde" goes on its own line over the price**, in every card, with or without the heart: beside it a long price would not fit in one line.
- **Siguiendo.** The kit's bar over the cards, in one line also on a phone: the filter at the left, bold and without a border, and the order at the right. Two columns of the same card, without the ribbon of the whole rise; the last change and its date go in a lavender band at the foot. **Búsquedas**, rows in one card. **Avisos**, one card up to 628: its title, the switch over everything, groups split by lines, the frequency in one line, and "Guardar cambios" at the right under a line of the whole width (the whole width of the card on a phone).
- **Permission windows** are the sign-in's, with the notice at 200 px (270 on a phone) and two buttons, main and `outline`. Nothing is checked beforehand.
- **After a click** that removes its own button, the focus goes to the sentence that says what happened. A button that opens a window takes the focus first (Safari does not give it on a click) and is `aria-disabled`, not `disabled`, while it waits: the window gives the focus back to it.

## Saving in the account (SPEC 17b, part B)

The approved mockup and the table of changes are in the spec.

- **Save line** (`saved/KeepLine.tsx`). A sentence that says where the data is, then the buttons: `outline` to save, text to forget. Saved, a check and the date in bold replace the save button. The same piece in the calculator and in "Mi perfil".
- **Two versions.** The sign-in's window, 680 px wide: two option cards, side by side from 640 px, one over the other on a phone. None is marked and the main button is off until one is. The chosen card has the action border and the lavender fill. "Más reciente" is a tag, not a recommendation.
- **"Guardar esta respuesta"** is `outline` with a bookmark, beside "Seguir estos proyectos". **The bookmark is our own drawing** (`OWN_ICONS` in `lib/icons.ts`): the kit has none.
- **Guardado.** Simulation and profile in two cards, one column on a phone; the answers below, whole width, each opening with its date. "Borrar" is a text button in `destructive`, without a second question: only what the account keeps goes.

## Advisor waiting animation (SPEC 11e)

While a reply runs, the line in progress ("Pensando…" or the newest running step) shows three balls on an orbit seen in depth, the "giroscopio", and its text shimmers. Only that line moves: one loop at a time, never on a done step. Code in `components/advisor/ThinkingOrbit.tsx` and `ShimmerText.tsx`.

- **Orbit.** A circle tilted on X (68° ± 16°, wobbling at 1.3 rad/s), rolled on Z (0.9 rad/s) and projected with perspective `F = 5.4·R`; the balls go round at 4.2 rad/s, 120° apart. Depth `d` (0 behind, 1 in front) sets the scale (0.6 to 1.2), the opacity (0.35 to 1) and the z-index. Box 24 px in the steps (the approved preview was 44), radius 30 % of the box, balls 25 % in `bg-action`. Speed 1.0×, a constant. The formulas are in SPEC 11e and in `orbitFrame`.
- **Shimmer.** A wave of color crosses the letters: each goes from `text-secondary` to `action` and back, 1.8 s `ease-in-out`, at `action` at 20 % of the cycle and gray again at 40 %; each letter starts 60 ms after the one before. Color, never opacity: both ends keep 4.5:1 on the white card (`action` 4.86:1), and `tokens/contrast-pairs.json` checks them. Letters are grouped by word, so a long step breaks only between words.
- **Still state.** Under `prefers-reduced-motion: reduce` the orbit shows one fixed frame (t = 0.12 s: two balls in front at the sides, one behind, at least 2 px apart) and starts no loop; the letters have no animation and stay `text-secondary`. It follows a change of the preference while shown. The screenshots use this state.
- **How it moves.** `requestAnimationFrame`, timed by the clock, changing only `transform` and `opacity`; it stops when the line goes away and while the tab is hidden, then resumes where it was. Not `@keyframes`: they cannot project a tilt that changes. No animation library for three dots.
- **CSP.** Every per-frame style and each letter's delay is set through the CSSOM from a ref, never as a `style` attribute, which `style-src` (no `'unsafe-inline'`) blocks. The `shimmer` keyframes live in `styles/global.css` and are used only with `motion-safe:`.
- **Screen readers.** The balls and the letters are `aria-hidden`; the line's text is once in an `sr-only` span, so the live region says "Pensando…" and each step whole, never spelled. The letters are drawn from `data-char` by `::before`, so the page holds the text only once.
- **Not Claude's spark.** Only the idea of motion in depth comes from Claude's animation. Its spark is Anthropic's mark and would blur whose product this is, so the site uses three plain balls in its own action color.

## Calculator, "¿Me alcanza?" and comparison (SPEC 11d)

From the kit's *Tenancy Application* (form cards), *Rental Portfolio* (figures) and the table of the detail page.

- **Form.** White cards, 1.5 px `border-input`, 8 radius, 24 padding, with a bold `text-title`. Inputs 48 high with the label always above, "$" or the unit inside, the error under the field in `text-destructive`, shown once the person leaves it. Money gets its thousands dots on leaving. Choices of two (VIS, area) are the kit's option chips on native radios. The credit settings fold in a `<details>`.
- **Result.** "Puedes comprar hasta" over the price in `text-price-lg`, the limit in a sentence, then a two-column list of figures (one column on a phone), the payment as a share of income on an 8 px bar with marks at 30 and 40 % (the text carries the meaning), the construction months and the button to the search. No sticky column.
- **"¿Me alcanza?".** A card under the price card. Because of it, the project page's right column is no longer sticky: both together are taller than a laptop screen.
- **Comparison table.** Header row on `bg-subtle`, 1.5 px `border` between rows, row headers at the left from 1024 px; below, each label spans two columns over its values. Price per m² in `tabular-nums`; the lowest is marked with the words "Menor $/m²", never color alone. The change badge goes without its icon.
- **Selecting.** "Comparar" in a white chip over the card image's top right corner, a sibling of the card link; the floating "Comparar (N)" bar at the bottom (over the list's column from 1024 px).
- **Finance islands** (JavaScript budget, `docs/frontend.md`): `cx` instead of `cn`, so no class overrides another; the select's chevron is drawn in CSS.
- **Checkbox on a server-rendered island:** native, drawn like `ui/checkbox`. Radix adds a hidden input with a `style` attribute, which the CSP blocks.

## Kit assets

- **Icons** come from the private submodule `kit/` (`sobreplano-kit`, 115 SVG with `currentColor`) through `src/lib/icons.ts`. Without the submodule, the build uses our own drawings in `src/assets/icons-fallback/`. Each icon the site uses must be listed in `ICON_NAMES` and have a fallback; a test checks both.
- **Never commit kit files to this repository:** no `.fig`, PNG, icons, illustrations or photos. The UI8 license forbids redistributing them; they may only ship inside the built site.
- **The project image** is the developer's own (SPEC 14), loaded by the browser from the developer's site, with its credit and the reference notice. It is never copied: no photo of a developer goes into this repository or into the build, and `og:image` keeps our drawing.
- **The floor plan** opens in a centered white dialog (16 radius, `shadow-float`, up to 1024 wide) over an `action-dark` backdrop at 80 %, with a ghost "Cerrar" and the plan whole. While it loads its frame beats with `media-pulse`, the same loop as the other images: no spinner.
- **The drawing** `src/assets/project-placeholder.svg` is our own, in the kit's purples, not a kit asset. It is the fallback: a project without images, or an image that fails, shows it, decorative (`alt=""`). It may be replaced by an illustration in the same style, never by a realistic photo.
