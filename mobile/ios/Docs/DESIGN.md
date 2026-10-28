# Design handoff

Figma file: https://www.figma.com/design/AkuH6tXFjOJNX4JQdbuzkU
Source screens inspected through Figma design context: home `2:110`, registration `2:36`,
profile `2:303`, settings `11:676`, country list `2:140`, appearance `10:133`.
Home was re-read for the iOS task; the earlier design-context outputs and the supplied Android
project are also retained in the conversation context. No Figma changes were made for this task.

## Shared design

Background dark #0A111B, surface #131F2C, elevated #1A2A39, text #F1F6F7,
muted #91A4AE, accent #BAF57B. Light mode uses #F4F7F2 / white / #E9EFE5,
text #1B2A20, muted #617168, green text #386C24. Full values are in Theme.swift.
Side spacing 26 pt, major buttons min 56 pt, country/list rows min 72 pt,
corners 16 pt, connection rings 249/217/175 pt.

27 original local SVG assets are copied byte-for-byte from the supplied Android archive.
No temporary Figma URLs are used by the app. Original dimensions and SHA-256 hashes are
in Design/asset-manifest.json; known Figma node IDs are in Design/figma-provenance.json.
Assets.xcassets contains exact 1x/2x/3x PNG rasterizations. Logos/flags retain original colors;
monochrome glyphs use native template tinting to support both themes.

## Deliberate iOS adaptations

- Native SwiftUI layouts, safe areas, status bar, keyboard, back navigation and confirmation dialogs.
- System iOS font, not bundled Inter. Exact typography is not claimed.
- Extra Apple placeholder button next to Google/Telegram.
- Scrolling forms for small iPhones and larger text; content width limited on iPad.
- Sample identity/entitlement and clear unprotected-demo labels replace misleading production claims.
- No purchase link in Store Preview or Release. Actual store payment policy still needs review.

A native screenshot comparison has NOT been performed here because no iOS runtime is available.
Included XCUITests will produce captures after running on a Mac. Figma screenshots are references,
not executable app captures, and no flattened screen images are embedded in the interface.
