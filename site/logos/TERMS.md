# Venue logos: sources and terms

Checked 2026-12-09. Intended use: a 14–16 px mark beside the venue's name in tables and a
question list on https://maskys.github.io/idea-markets/, a non-commercial research site.
The mark only identifies where a price comes from. It never appears in charts and never
implies endorsement. This file records what each venue publishes. It is not legal advice.

| Venue | File | Kind | Brand colour | Verdict |
|---|---|---|---|---|
| Polymarket | polymarket.svg (black, monochrome); polymarket-blue.svg (blue tile) | square icon, 512×512 | Poly Blue #2E5CFF (also black, white) | allowed with conditions |
| Kalshi | kalshi.svg | wordmark only, 300×88 (Kalshi offers no icon) | #00B67A (light mode) / #00DD94 (dark mode) | allowed with conditions |
| Manifold | manifold.svg | crane mark, 24×24 viewBox, stroke only | logo stroke #4337C9; listed primary #6366f1 | allowed with conditions (implied) |

SHA-256 of the files as saved:

```
8d4ccc45f62f9909767d4d331484bf315661169cdcb59ae4b07675469533d884  polymarket.svg
307075c273fc0ddd765e7b028f6ad9c249c78452ec04a4dcc4a558bba9b24cbf  polymarket-blue.svg
a7714dbfb8f28fccd2037d987e3d633a7d4d84bc065203cd5d8b217202dfc6fa  kalshi.svg
ed9bc47c57d766fc9fdd14b4dbbf3d269f259b0f5694d0fd0309cb8a64a0100e  manifold.svg
```

---

## Polymarket

### Sources
- Brand page: https://polymarket.com/brand (no date on page; read 2026-12-09). Listed as
  "Official logos and brand guidelines" in https://polymarket.com/llms.txt.
- Logo pack ("Download Logo Pack" button):
  https://polymarket-upload.s3.us-east-2.amazonaws.com/polymarket-logos.zip
  (Last-Modified 2025-10-09; `icon-black.svg` inside dated 2025-10-09, `icon-blue.svg` dated
  2025-09-18)
- "Download All Assets" button:
  https://polymarket-upload.s3.us-east-2.amazonaws.com/pm-logos-and-fonts.zip (contents dated
  2026-03-05; holds the same icon SVGs, byte for byte)
- Terms of Use: https://polymarket.com/tos ("Effective as of August 11, 2026")
- Builder Program Code of Conduct: https://builders.polymarket.com/code-of-conduct
  ("Last updated: October 30, 2026"). It binds Builder Program participants only.

### Files
- `polymarket.svg` is `icon-black.svg` from `polymarket-logos.zip`: the mark alone in black
  on a transparent 512×512 canvas. It is the default because the brand page says "Monochrome
  usage is preferred". The same pack has `icon-white.svg` for dark backgrounds.
- `polymarket-blue.svg` is `icon-blue.svg` from the same ZIP: a 512×512 square, fill #2E5CFF,
  with a white mark (the app-icon form).
- The ZIP also has `logo-*` wordmarks and PNGs of each. The brand page also offers 512×512
  icon PNGs, for example
  https://polymarket.com/_next/static/immutable/media/icon-black.2nuuvtt_-0mm-.png and
  https://polymarket.com/_next/static/immutable/media/icon-blue.2hcozu0ow5v50.png

### Terms (verbatim)
Brand page:
> "The Polymarket wordmark and logo should be used in all references to Polymarket as space
> allows. Monochrome usage is preferred with the brand colors below."

> "Use these brand colors consistently across all Polymarket materials. The primary blue
> should be used for key actions and brand moments."
> "Poly Blue Hex: #2E5CFF RGB: 46 92 255" · "Black Hex: #000000" · "White Hex: #FFFFFF"

Terms of Use, "Intellectual Property Rights / Ownership & License":
> "The Company, Blockratize or its licensors own all right, title, and interest, including all
> intellectual property rights, in and to the Site, any other Interface, and Features,
> including any related content and technology, unless otherwise indicated. Subject to the
> Terms, the Company hereby grants you a personal, limited, revocable, non-exclusive,
> non-sublicensable, non-transferable license to use, copy, and distribute in connection with
> such use the Site, any other Interface, and Features. This license is solely intended to
> allow you to access, use or otherwise interact with the Site, any other Interface, and
> Features."
> "You acknowledge and agree that you do not receive any other rights to the Site, any other
> Interface, or Features other than those specified in the Terms."

Terms of Use, arbitration carve-out:
> "the Parties are NOT required to arbitrate any claims for the alleged unlawful use of
> copyrights, trademarks, trade names, trade dress, logos, trade secrets, or patents"

Builder Program Code of Conduct (applies to builders, not to this site unless it joins):
> "Obtain our approval before speaking on our behalf. Press releases, marketing, and any use
> of our name or logo require prior written approval and must follow Polymarket's marketing
> guidelines."
> "Make clear that your product is yours and not Polymarket's."

No size, clear-space or modification rules are published. The Terms of Use contain no
trademark licence and no trademark policy.

### Verdict: allowed with conditions
The brand page offers the logo files for download and says the logo "should be used in all
references to Polymarket". That covers labelling a price as Polymarket's. Conditions:
- Use the official files unaltered, in Poly Blue, black or white only. Monochrome is
  preferred, hence `polymarket.svg` (black), or `icon-white.svg` from the pack on dark
  backgrounds.
- Don't imply affiliation (Code of Conduct spirit; ordinary trademark law).
- If the site ever joins the Builder Program, get written approval first.

---

## Kalshi

### Sources
- Brand kit page: https://kalshi.com/brandkit (no date on page; "© 2026 Kalshi Inc."; read
  2026-12-09). It sits behind a Vercel security checkpoint, so curl gets HTTP 429; open it in
  a browser.
- Kit ZIP ("Download Brand Assets"): https://kalshi.com/brandkit/kalshi-brand-kit.zip (logo
  files dated 2026-08-04; 4,272,347 bytes; sha256
  b85798c0bc55fe507f7238c2f151f623b1a892a46ec7006f9d37d79fb371d58b, identical to the copy in
  ~/Downloads/kalshi-brand-kit.zip)
- Brand contact on the page: creative@kalshi.com (not contacted)

### File
`kalshi.svg` is `Kalshi Brand Kit/01 Logo/SVG/Kalshi-Logo_Lightmode-Green.svg` from the kit:
a 300×88 wordmark, fill #00B67A.
**Kalshi offers no icon or square mark.** The kit has four colourways of the wordmark (Black,
White, Lightmode-Green, Darkmode-Green) as SVG, PDF and PNG, plus tagline lockups and social
graphics. kalshi.com uses a favicon (https://kalshi.com/Kalshi_Favicon.png), but the kit does
not offer it. Taking it, or cropping the wordmark to its "K", conflicts with the rules below.
At 14–16 px tall the wordmark is about 48–55 px wide.

### Terms (verbatim, brand kit page)
> "Our Logo is a simple and modern wordmark, please follow these guides to ensure it always
> looks its best."

Clear space:
> "The minimum clear space is equal to double the stem of the K, as defined by X in the
> diagram."
(At 16 px tall the K stem is about 3.8 px, so clear space is about 7.7 px. The lockup sections
instead say "equal to the width of the K".)

Misuse:
> "The Logo should not be misinterpreted, modified or added to. No attempt should be made to
> alter the Logo in any way. Its orientation, color and composition should remain as
> indicated in this document, no exceptions."
> "DO NOT use old versions of the logo from the internet." "DO NOT stretch or warp the logo."
> "DO NOT use logo as masks." "DO NOT crop the logo." "DO NOT apply random colors to the
> logo." "DO NOT apply textures or effects to the logo."

Sizing:
> "As a rule of thumb, keep it to about a quarter of the container width ... sizing it any
> larger, or letting it crowd the surrounding grid and margins, is never acceptable."

Colour:
> "Use the black wordmark on white backgrounds and the white wordmark on black backgrounds.
> The Lightmode Green wordmark is designed exclusively for white backgrounds, while the
> Darkmode Green wordmark is designed exclusively for black backgrounds."
> Do: "Use the logo exactly as provided, without altering its proportions, color, or
> spacing." "Maintain the minimum clearspace around the logo at all times." "Choose an
> approved background and logo color combination from the palette above."
> Don't: "Place the logo on low-contrast or visually busy backgrounds." "Add effects such as
> shadows, outlines, or gradients to the logo."

Palette: Lightmode Green #00B67A, Darkmode Green #00DD94, Dark Green #014737, Light Gray
#F5F7F4, Black #050D0A, White #FFFFFF.

Usage Terms:
> "The term “Marks” includes anything we use to identify our goods or services, including our
> names, logos, icons and design elements. By using Kalshi's Marks, you agree that we own them
> and that any goodwill generated by your use benefits us."
> "Permission to use our Marks is limited in the following ways:
> - Only use our Marks if they adhere to these brand guidelines.
> - The permission we grant is non-exclusive (we can give it to others) and non-transferable
>   (you cannot give it to others).
> - We may update this guide, and any changes must be reflected in your usage within a
>   reasonable time.
> - We can review your use of our Marks and require changes if needed.
> - We may terminate permission to use our Marks at any time, and usage must stop promptly."
> "If your project uses Kalshi's API or data, you may reference Kalshi by name, but do so
> precisely and accurately, and do not imply endorsement, partnership or affiliation."

### Verdict: allowed with conditions
The kit grants permission to anyone who follows the guidelines. Conditions:
- Use the full wordmark exactly as supplied: no icon, no crop to "K", no favicon.
- Use only approved colour/background pairs: Lightmode Green or Black on white; Darkmode
  Green or White on black. Avoid low-contrast or busy backgrounds, such as tinted table rows.
- Keep clear space of about two K-stems around it and don't stretch, recolour or add effects.
- Don't imply endorsement, partnership or affiliation.
- Recheck the guide from time to time: Kalshi may change it, demand changes, or end the
  permission.
- If a wordmark is too wide for the list, the brand kit explicitly permits naming Kalshi in
  plain text.

### Adjacent issue (not about logos; flag for the data side)
"Kalshi Data Terms of Use", https://kalshi-public-docs.s3.amazonaws.com/kalshi-data-terms-of-service.pdf
(undated; found by search, not traced to a kalshi.com link) limits Kalshi Data to "personal
use for non-commercial purposes" and prohibits, without prior written authorization,
"copying, reproducing, ... publicly displaying, publishing ... in relation to any Kalshi
Data". The Developer Agreement v1.1 (https://assets.kalshi.com/Kalshi-Developer-Agreement.pdf)
§3.1 bars sharing API data with third parties without written authorization. Publishing
Kalshi historical prices on a public site may need its own review.

---

## Manifold (manifold.markets)

### Sources
- Press kit: https://manifold.markets/press (no date on page; announced 2025-11-04 at
  https://manifold.markets/post/new-press-kit-page; read 2026-12-09)
- Mark file: https://manifold.markets/logo.svg (linked from the press kit as "Logo (SVG)").
  Also https://manifold.markets/logo.png (1500×1500) and https://manifold.markets/logo-white.svg
- Source repo: https://github.com/manifoldmarkets/manifold/blob/main/web/public/logo.svg (last
  changed 2023-09-07, commit 9766c841), byte-identical to the served file. Repo licence:
  MIT, https://github.com/manifoldmarkets/manifold/blob/main/LICENSE.md
- Terms of Service: https://docs.manifold.markets/terms ("Last updated January 31st, 2026")

### File
`manifold.svg` is https://manifold.markets/logo.svg: the origami crane ("Foldy"), 24×24
viewBox, stroke-only drawing, stroke #4337C9, stroke-width 0.6. At 14–16 px the strokes
render about 0.35–0.4 px wide and will look faint. Raising stroke-width would modify the
mark, and the press kit publishes no rule on that.

### Terms (verbatim)
Press kit:
> "Brand assets and marketing materials for Manifold Markets"
> "Logo Usage — Use SVG format when possible for scalability — Use white logo on dark
> backgrounds"
> "Primary / Indigo #6366f1 rgb(99, 102, 241)" · "Yes / Teal #14b8a6" · "No / Scarlet #f75836"
> "Indigo is the primary brand color for general UI elements"
> "For press inquiries and additional assets, please contact: info@manifold.markets"

Terms of Service, §2 Intellectual Property Rights:
> "the trademarks, service marks, and logos contained therein (the "Marks") are owned or
> controlled by us or licensed to us, and are protected by copyright and trademark laws ...
> The Content and the Marks are provided on the Site "AS IS" for your information and
> personal use only. Except as expressly provided in these Terms of Use, no part of the Site
> and no Content or Marks may be copied, reproduced, aggregated, republished, uploaded,
> posted, publicly displayed, encoded, translated, transmitted, distributed, sold, licensed,
> or otherwise exploited for any commercial purpose whatsoever, without our express prior
> written permission."
> "you are granted a limited license to access and use the Site and to download or print a
> copy of any portion of the Content ... solely for your personal, non-commercial use. We
> reserve all rights not expressly granted to you in and to the Site, the Content and the
> Marks."

MIT licence (repo, covers the logo file as part of the repository):
> "Permission is hereby granted, free of charge, to any person obtaining a copy of this
> software and associated documentation files ... to use, copy, modify, merge, publish,
> distribute ... subject to the following conditions: The above copyright notice and this
> permission notice shall be included in all copies or substantial portions of the Software."
The MIT licence covers copyright in the file, not trademark rights in the Manifold name or
logo.

No size, clear-space or modification rules are published.

### Verdict: allowed with conditions (implied, not an explicit grant)
The public press kit offers the logo for download with usage notes, and this use is
non-commercial and only identifies the source. The Terms of Service bar commercial use
without written permission, and their "personal use" wording is narrower than public
display. Manifold publishes no explicit third-party trademark licence. Conditions:
- Non-commercial use only.
- Use the SVG unaltered, and use `logo-white.svg` on dark backgrounds.
- Don't imply endorsement.
- If the site ever earns revenue, get written permission (info@manifold.markets).
