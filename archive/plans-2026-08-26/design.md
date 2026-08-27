# ORBIQT Design System

This document is the shared visual and implementation reference for every ORBIQT page. Use it to prototype quickly without drifting away from the finished landing page.

The current implementation in `frontend/` is the source of truth when this document and the code disagree.

## 1. Product character

ORBIQT should feel:

- Precise, technical, and mission-ready.
- Premium without becoming decorative or flashy.
- Dark, spacious, and focused, with controlled orange energy.
- Animated enough to feel alive, while keeping content readable and stable.
- Credible for satellite operators, ground stations, government, and research teams.

Avoid:

- Purple or unrelated neon colors.
- Generic gradient blobs, random rectangles, or filler imagery.
- Custom AI-style SVG icons. Use Lucide icons.
- Excessive animation on every word or control.
- Small body copy, weak contrast, or oversized empty areas.
- Animation transforms that alter established layout positioning.

## 2. Frontend foundation

| Area | Standard |
| --- | --- |
| Framework | Next.js 16 App Router |
| Language | TypeScript and React 19 |
| Styling | Global CSS plus component CSS; Tailwind is available but is not the primary visual system |
| Font | Poppins through `next/font/google` |
| Icons | `lucide-react` only |
| Motion | CSS, Motion, GSAP, and the local React Bits-derived components |
| Smooth local scrolling | Lenis inside `ScrollStack`; do not apply it globally without a specific need |
| WebGL effects | OGL for `SideRays` and `SpecularButton` |

The global application shell belongs in `frontend/src/app/layout.tsx`. The fixed navbar and `ScrollRevealObserver` must remain there so they work on every route.

## 3. Brand tokens

The canonical tokens live in `frontend/src/app/globals.css`.

```css
:root {
  --paper: #0a0b0a;
  --paper-2: #131412;
  --ink: #f5f3ee;
  --muted: #9b9a93;
  --line: rgba(255, 255, 255, 0.1);
  --accent: #f2791b;
  --green: #65d692;
  --page-gutter: clamp(24px, 4vw, 72px);
  --section-inset: clamp(0px, 1.8vw, 28px);
  --navbar-offset: 102px;
}
```

### Color roles

| Token | Role | Usage |
| --- | --- | --- |
| `--paper` | Main background | Page canvas and darkest surfaces |
| `--paper-2` | Raised surface | Cards, metric strips, panels |
| `--ink` | Primary text | Headings, important labels, active navigation |
| `--muted` | Secondary text | Descriptions, metadata, helper text |
| `--line` | Structural border | Card borders, dividers, glass capsules |
| `--accent` | ORBIQT orange | Primary actions, active states, dots, signal accents |
| `--green` | Live/success status | Live indicators and positive operational states only |

### Approved supporting values

- Strong orange surface: `#bc5312`.
- Light orange highlight: `#ffbd65` or `#ffd7a0`.
- Warm yellow ray: `#eab308`.
- Primary CTA text: `#14100b`.
- Glass surface: `rgba(255, 255, 255, 0.055)`.
- Strong action capsule: `rgba(255, 255, 255, 0.14)`.
- Standard card border: `rgba(255, 255, 255, 0.07)` to `0.10`.

Use orange as an accent, not as a full-page fill. Green is semantic and should never replace orange as the brand color.

## 4. Typography

Poppins is the only site font. Load weights `400`, `500`, `600`, and `700` through `next/font/google`.

### Type scale

| Style | Recommended CSS | Use |
| --- | --- | --- |
| Hero display | `clamp(56px, 6vw, 86px)`, weight `600`, line-height `0.98–1.04` | Landing or major product statement |
| Page display | `clamp(44px, 5vw, 72px)`, weight `600`, line-height `1.02–1.06` | Interior page hero |
| Section display | `clamp(36px, 4vw, 58px)`, weight `600`, line-height `1.06` | Main section titles |
| Card title | `15–20px`, weight `600` | Feature and solution cards |
| Body large | `16–18px`, weight `400`, line-height `1.65–1.75` | Hero and page introductions |
| Body | `15–16px`, weight `400`, line-height `1.55–1.7` | Normal content |
| Small/meta | `12–14px`, weight `400–600` | Labels and metadata |
| Eyebrow | `11px`, weight `700`, tracking `0.28em`, uppercase | Section category label |

Shared display heading:

```css
.display {
  margin: 0;
  font-family: var(--font-poppins), Poppins, Arial, Helvetica, sans-serif;
  font-weight: 600;
  letter-spacing: -0.045em;
  line-height: 1.06;
}
```

Rules:

- Use sentence case for headings.
- Use an orange period through `<span className="dot">.</span>` when it fits the established heading style.
- Keep body text at least `15px` on desktop and `14px` on mobile.
- Keep readable text lines near `45–70` characters.
- Do not use thin font weights on the dark background.
- Use forced `<br />` breaks only for deliberate desktop compositions; remove or override them on narrow screens if they create awkward wrapping.

## 5. Layout system

### Global page shell

Use `.site-shell` for all primary horizontal alignment:

```css
.site-shell {
  position: relative;
  z-index: 2;
  width: min(1680px, calc(100% - (var(--page-gutter) * 2)));
  margin-inline: auto;
}
```

This guarantees equal left and right gutters. Do not use independent left/right margins for main page sections.

### Fixed navbar spacing

- Desktop navbar offset: `102px`.
- Mobile navbar offset: `90px`.
- `.app-content` owns the navbar clearance.
- `.orbiqt-page` currently cancels and reapplies that offset to preserve the landing-page background and ray coordinates.
- A new page using `.orbiqt-page` must not add another top padding for the navbar.
- Anchored sections use `scroll-margin-top: calc(var(--navbar-offset) + 12px)`.

### Section spacing

Use these ranges unless a page has a clear reason to differ:

| Context | Desktop | Mobile |
| --- | --- | --- |
| Major section vertical padding | `72–116px` | `52–72px` |
| Compact section vertical padding | `52–76px` | `40–56px` |
| Heading to body gap | `18–28px` | `14–22px` |
| Heading group to cards | `48–88px` | `32–48px` |
| Card grid gap | `24–40px` | `16–22px` |
| Internal card padding | `24–32px` | `20–24px` |

Use `--section-inset` when content needs a small inset inside `.site-shell`. Never solve an alignment issue by assigning unrelated values to each section.

### Grid defaults

- Two-column narrative section: `minmax(0, 1fr) minmax(280px, 0.82fr)`.
- Three-card feature grid: `repeat(3, minmax(0, 1fr))`.
- Four-step process grid: `repeat(4, minmax(0, 1fr))`.
- Use `minmax(0, ...)` so long content cannot force horizontal overflow.
- Collapse multi-column layouts at `800px`; reduce gaps around `1100px` before collapsing.

### Breakpoints

| Breakpoint | Behavior |
| --- | --- |
| Above `1100px` | Full desktop composition |
| `801–1100px` | Compact desktop/tablet; reduce gaps and component dimensions |
| `800px` and below | Mobile navigation and stacked page layouts |

Always verify at `320`, `375`, `768`, `1024`, `1440`, and `1920px`.

## 6. Page canvas and atmosphere

Every marketing page may reuse the ORBIQT canvas:

```css
.orbiqt-page {
  background:
    radial-gradient(circle at 18% 7%, rgba(242, 121, 27, 0.1), transparent 33%),
    radial-gradient(circle at 77% 20%, rgba(101, 214, 146, 0.06), transparent 37%),
    linear-gradient(180deg, #0a0b0a 0%, #08090a 100%);
}
```

The sparse orange/white star texture from `.orbiqt-page::before` is part of the visual identity. Keep its opacity low enough that it never competes with copy.

Use `SideRays` only in a hero or one major visual moment per page. The landing-page preset is:

```tsx
<SideRays
  speed={0.7}
  rayColor1="#eab308"
  rayColor2="#eab308"
  intensity={4}
  spread={2.1}
  origin="top-right"
  tilt={0}
  saturation={1.7}
  blend={0.72}
  falloff={1.1}
  opacity={1}
/>
```

Do not place dense text directly over the brightest rays.

## 7. Global navigation

The navbar is a three-part floating layout:

```text
[ ORBIQT logo ]   [ centered navigation capsule ]   [ Sign in | Book a Demo ]
```

Rules:

- Keep `Navbar` in `frontend/src/app/layout.tsx`; individual pages must not render another navbar.
- Desktop uses a three-column grid so the navigation capsule remains mathematically centered.
- Header height is driven by the current `86px` navigation row plus top padding.
- Navigation and action groups use dark glass capsules with `18px` backdrop blur.
- Active navigation uses orange text over a low-opacity orange surface.
- Mobile must retain every link inside the menu panel.
- Minimum interactive height is `44px` where space permits.
- Focus uses a `2px` orange outline with `3px` offset.

Routing note: hash links such as `#solutions` work only on the landing route. When new routes are added, global links back to landing sections should use `/#solutions`, `/#why`, and similar absolute landing-page hashes. Route-specific links should use real paths and an active route state.

## 8. Buttons and actions

Use `SpecularButton` for primary, secondary, and navbar actions. Do not introduce a new button visual for each page.

### Primary orange action

```tsx
<SpecularButton
  href="/target"
  size="sm"
  className="hero-specular"
  tint="#f2791b"
  tintOpacity={0.94}
  blur={8}
  lineColor="#fff1d6"
  baseColor="#bc5312"
  intensity={1.2}
>
  Book a Demo
</SpecularButton>
```

### Secondary glass action

```tsx
<SpecularButton
  href="/target"
  size="sm"
  tint="#ffffff"
  tintOpacity={0.08}
  blur={10}
  lineColor="#f2791b"
  baseColor="#4b4f4c"
  intensity={1.1}
>
  Learn More
</SpecularButton>
```

Button rules:

- Primary actions use orange; secondary actions use a dark glass surface.
- Use one primary CTA per visual group.
- Keep labels short and action-oriented.
- Prefer a Lucide `ArrowRight` icon instead of a text-drawn arrow.
- Buttons must support hover, active, focus-visible, disabled, and `aria-disabled` states.
- Do not add large translation or bounce effects to buttons.

## 9. Icons

Use `lucide-react` for all interface icons.

- Standard icon size: `18–22px`.
- Standard stroke width: `1.6–1.8`.
- Icons inherit the current text or accent color.
- Icon-only buttons require an `aria-label`.
- Decorative icons use `aria-hidden="true"`.
- Do not hand-draw replacement SVGs.
- Use `GlassIcons` when the icon is a featured visual object, not for every inline icon.

## 10. Surfaces and cards

### Base surface

```css
.surface {
  border: 1px solid rgba(255, 255, 255, 0.07);
  border-radius: 14px;
  background: rgba(19, 20, 18, 0.82);
  box-shadow: 0 18px 30px rgba(0, 0, 0, 0.28);
  backdrop-filter: blur(7px);
}
```

### Component selection

| Need | Component | Guidance |
| --- | --- | --- |
| Pointer-responsive feature card | `SpotlightCard` | Use orange spotlight around `rgba(242, 121, 27, 0.16–0.20)` |
| Highlighted group border | `BorderGlow` | Use once around a meaningful group, not around every card |
| Primary CTA | `SpecularButton` | Default action component |
| Hero status/visual card | `TiltedCard` | Low rotation, typically `6–8`; scale no higher than `1.04` |
| Featured icon | `GlassIcons` | Use with Lucide icons and the orange gradient |
| Localized stacked content | `ScrollStack` | The scroll must stay inside the component region |
| Rotating audience/use-case deck | `CardSwap` | Use for supplementary categories, never for critical content |
| Metric emphasis | `ShinyText` | Use only on values or very short labels |
| Scroll entrance/exit | `data-scroll-reveal` | Use on sections and direct content groups |

### Card rules

- Card radius: `12–16px`; use `14px` as the normal default.
- Pill radius: `999px`.
- Use a subtle border before adding a strong shadow.
- Keep card titles and descriptions visually grouped.
- Use a maximum of one high-attention interaction per card.
- Important information must remain readable without hover.
- Card grids should align their top and bottom edges where possible.

## 11. Motion system

Motion has three levels:

1. Ambient motion: slow hero art, rays, navbar breathing, or satellite drift.
2. Scroll motion: sections reveal as they enter and reset as they leave.
3. Interaction motion: spotlight, specular border, tilt, or a small hover lift.

Do not stack all three levels at high intensity on the same element.

### Scroll reveal

Available values:

```tsx
<section data-scroll-reveal="up" data-scroll-delay="80" />
<div data-scroll-reveal="left" />
<div data-scroll-reveal="right" />
<div data-scroll-reveal="soft" />
```

Canonical transition:

- Duration: `680ms`.
- Easing: `cubic-bezier(0.22, 1, 0.36, 1)`.
- Up distance: `28px`.
- Horizontal distance: `34px`.
- Stagger: usually `80–120ms`.

For paired content, reveal the heading from the left and its supporting content from the right. For card grids, use an upward reveal with a restrained stagger.

### Critical transform rule

`data-scroll-reveal` animates the CSS `transform` property. It can overwrite transforms already used for centering, rotation, scale, or absolute positioning.

When an element already depends on `transform`:

1. Put `data-scroll-reveal` on a wrapper whenever possible.
2. If a wrapper is impossible, define a component-specific reveal rule that preserves the base transform.

Example:

```css
.positioned-art {
  top: 50%;
  transform: translateY(-50%);
}

.positioned-art[data-scroll-reveal="right"] {
  transform: translate3d(34px, -50%, 0);
}

.positioned-art[data-scroll-reveal="right"].is-visible {
  transform: translate3d(0, -50%, 0);
}
```

Never attach a generic scale reveal to a full section containing absolute artwork unless its clipping and geometry have been verified.

### Motion limits

- Ambient loop duration: `6–12s`.
- Hover transition: `150–220ms`.
- Entrance transition: `600–750ms`.
- Normal hover lift: `1–3px`.
- Normal card scale: no more than `1.04`.
- Avoid movement that makes text difficult to select or read.

All effects must respect `prefers-reduced-motion`. The static state must remain complete and visually correct.

## 12. Imagery

- Use dark aerospace imagery with warm orange illumination.
- Prefer transparent PNG assets for layered hero compositions.
- Keep Earth, satellite, and overlays in separate layers when independent motion is needed.
- Use `next/image` for meaningful content images.
- Decorative images may use `alt=""` and `aria-hidden="true"`.
- Preserve original aspect ratio unless a deliberate crop has been designed.
- Use masks only to blend an image into the page, never to hide composition problems.
- Do not add placeholder rectangles, unrelated stock imagery, or low-quality generated filler.

Current approved assets:

| Asset | Role |
| --- | --- |
| `/orbiqt-logo.png` | Global ORBIQT wordmark |
| `/hero-earth.png` | Hero Earth layer |
| `/hero_sat.png` | Independent hero satellite layer |
| `/Dish.png` | Ground-station solution artwork |
| `/Sattelite_in_space.png` | CTA satellite artwork |

## 13. Content style

ORBIQT copy should be concise, confident, and operational.

### Headings

- Lead with an outcome: “Predict every pass with confidence.”
- Keep primary headings to roughly `3–9` words.
- Avoid vague statements such as “Innovation for tomorrow.”
- Use satellite-domain language only when it adds precision.

### Body copy

- Explain the operational benefit in one or two sentences.
- Prefer concrete terms: visibility, signal quality, AOS/LOS, scheduling, coverage, reliability.
- Avoid unsupported superlatives.

### Calls to action

- Primary: “Book a Demo”, “Start Predicting”, “Explore Solutions”.
- Secondary: “View Documentation”, “See How It Works”, “Read the Insight”.

## 14. Accessibility and interaction

- Use semantic landmarks: `header`, `nav`, `main`, `section`, and `footer`.
- Every page has one `h1`; section headings use `h2`; cards use `h3`.
- Link each major section to its heading with `aria-labelledby` where practical.
- Use `aria-current` for active navigation.
- Keyboard focus must be clearly visible with the orange focus ring.
- Interactive targets should be at least `44px` tall on touch layouts.
- Do not rely on color alone for status.
- Keep primary text near `--ink` and secondary text no dimmer than `--muted` on normal surfaces.
- Decorative effects must use `pointer-events: none` and be hidden from assistive technology.
- Mobile overlays close on Escape, outside press, and link selection, and restore focus to the trigger.
- Reduced-motion users receive complete static content.

## 15. Standard page anatomy

Use this order for most new marketing pages:

```text
Global fixed navbar
Page hero
Proof or metrics
Primary problem/benefit section
Feature or solution cards
Process, use cases, or supporting content
Final CTA
Global footer
```

Starter structure:

```tsx
export default function ProductPage() {
  return (
    <div className="orbiqt-page interior-page">
      <main>
        <section className="page-hero site-shell" aria-labelledby="page-title">
          <div data-scroll-reveal="left">
            <div className="eyebrow">SOLUTION</div>
            <h1 id="page-title" className="display">
              Predict every pass<span className="dot">.</span>
            </h1>
            <p>Explain the operational result in one concise paragraph.</p>
            <SpecularButton href="#details" size="sm" className="hero-specular">
              Explore the Solution
            </SpecularButton>
          </div>

          <div className="page-hero-visual" data-scroll-reveal="right">
            {/* Purposeful product visual or status panel */}
          </div>
        </section>

        <section id="details" className="site-shell content-section" data-scroll-reveal="up">
          {/* Reusable cards or narrative layout */}
        </section>

        <section className="cta site-shell">
          {/* Shared final CTA pattern */}
        </section>
      </main>

      {/* Extract the landing footer before the first additional page and reuse it here. */}
    </div>
  );
}
```

## 16. Rapid-prototype page recipes

### Solution page

1. Two-column hero with product outcome and one product visual.
2. Three or four metrics in the existing metric strip.
3. Problem/benefit narrative with `SpotlightCard` features.
4. Localized `ScrollStack` for capabilities only when stacking improves comprehension.
5. Four-step implementation or forecasting workflow.
6. Shared CTA and footer.

### About page

1. Mission-led hero.
2. Credibility metrics.
3. Story or timeline using stable cards rather than an animated diagram.
4. Operating principles with Lucide icons.
5. Team or careers link.
6. Shared CTA and footer.

### Insights index

1. Compact hero with title and description.
2. Glass filter/search capsule.
3. Responsive article grid with one featured item.
4. Clear date, category, title, excerpt, and action on every card.
5. Newsletter surface and shared footer.

### Authentication page

1. Keep the global visual language but reduce ambient animation.
2. Use one centered glass panel, no decorative card carousel.
3. Use persistent field labels and visible validation.
4. Primary orange submit action and one subdued secondary link.
5. Keep trust/security copy concise.

## 17. Reuse and file organization

Before building the second page, extract repeated landing-page structures:

```text
frontend/src/components/
  Navbar.tsx
  Footer.tsx
  PageHero.tsx
  SectionHeading.tsx
  MetricStrip.tsx
  FinalCta.tsx
  ui/
    SpecularButton.tsx
    SpotlightCard.tsx
    BorderGlow.tsx
    GlassIcons.tsx
```

Recommended rules:

- Store repeated content in typed arrays and map it into shared components.
- Keep animation components client-side; keep ordinary page content server-rendered.
- Import shared component CSS once in the global layout when it is truly global.
- Use component-level CSS for isolated visual effects.
- Avoid copying an entire landing section into a new route.
- Add a variant prop to a stable shared component when the difference is intentional and reusable.

## 18. New-page checklist

### Visual consistency

- [ ] Uses Poppins and the canonical token palette.
- [ ] Uses `.site-shell` for equal page gutters.
- [ ] Maintains the fixed-navbar offset without shifting hero artwork.
- [ ] Uses Lucide icons only.
- [ ] Reuses approved buttons and cards.
- [ ] Body copy is at least `15px` on desktop.
- [ ] Orange is used as an accent, not a flood fill.
- [ ] Decorative imagery has a clear purpose.

### Motion

- [ ] Scroll reveals enter and exit cleanly.
- [ ] Existing transforms are not overwritten.
- [ ] Localized scroll components do not hijack page scrolling.
- [ ] Hover states are restrained and readable.
- [ ] `prefers-reduced-motion` produces a complete static page.

### Responsive and accessible

- [ ] No overlap or horizontal scrolling at `320px`.
- [ ] Verified at `320`, `375`, `768`, `1024`, `1440`, and `1920px`.
- [ ] Heading hierarchy is correct and there is one `h1`.
- [ ] Focus states and keyboard navigation work.
- [ ] Mobile retains all navigation and page actions.
- [ ] Decorative media is hidden from assistive technology.

### Engineering

- [ ] Shared structures were extracted instead of copied.
- [ ] Route links work from both the landing page and interior pages.
- [ ] Images have correct dimensions and meaningful alt text when needed.
- [ ] `npm run lint` passes without new warnings.
- [ ] `npm run build` passes.

## 19. Definition of done

A new ORBIQT page is ready when it feels like the same product at first glance, remains readable without animation, preserves equal gutters and navbar spacing at every breakpoint, introduces no dead links or removed functionality, and passes lint plus the production build.
