# Pawgangs — Brand Identity Design Audit

**Source of Truth:** `D:\Furrever\frontend-upstream`
**Date:** 2026-12-06

## 1. Color Palette (Extracted from `src/styles.css`)

Pawgangs uses an **Indigo + Warm Peach on Warm Cream** palette (defined in OKLCH in `src/styles.css`, converted here to exact sRGB HEX for email clients):

| Token | OKLCH (`src/styles.css`) | Exact HEX | Usage |
|---|---|---|---|
| `--ink` / `--primary` | `oklch(0.441 0.103 281.3)` | `#4a4a8a` | Primary brand indigo, headings, primary buttons, dark header/sidebar |
| `--primary-deep` | `oklch(0.36 0.1 281)` | `#353470` | Deep indigo hover/emphasis states |
| `--primary-foreground` | `oklch(0.985 0.012 85)` | `#fefaf1` | Warm off-white text on indigo surfaces |
| `--accent` | `oklch(0.849 0.087 49.1)` | `#fdbd9b` | Warm peach accent (logo paw badge, wordmark dot, peach CTA) |
| `--accent-foreground` | `oklch(0.38 0.1 281)` | `#3a3a76` | Deep indigo text/icon on peach surfaces |
| `--cream` / `--secondary` | `oklch(0.931 0.048 82.7)` | `#f8e6c5` | Warm cream secondary surface |
| `--background` | `oklch(0.975 0.022 84.6)` | `#fef6e7` | Page/email outer canvas background |
| `--card` | `oklch(0.995 0.006 85)` | `#fffdf9` | Elevated warm-white card surface |
| `--foreground` | `oklch(0.399 0.006 229)` | `#44484a` | Primary body copy |
| `--muted` | `oklch(0.948 0.03 82)` | `#f8ecd8` | Soft info/security notice boxes |
| `--muted-foreground` | `oklch(0.5 0.012 230)` | `#5d6569` | Secondary captions, expiry notes, footer copy |
| `--border` | `oklch(0.89 0.04 83)` | `#e8d9be` | Warm sand card and divider borders |
| `--coral` | `oklch(0.67 0.14 41)` | `#dc744d` | Warm coral highlight |
| `--success` / `--success-soft` | `oklch(0.484 0.086 156.3)` / `oklch(0.945 0.019 157.9)` | `#2f6d4a` / `#e3f1e8` | Verified / active states |
| `--danger` / `--danger-soft` | `oklch(0.529 0.129 16.4)` / `oklch(0.936 0.026 14.7)` | `#a94751` / `#fbe3e4` | Destructive / error states |

> Note: Pink (`#b8486b`) is **not** part of the Pawgangs brand palette and was removed from transactional emails.

## 2. Typography (Extracted from `src/routes/__root.tsx` & `src/styles.css`)

- **Imported Web Fonts:** `Manrope` (`500;600;700;800`), `Figtree` (`400;500;600;700`), `Young Serif` (`400`).
- **Headings (`h1`–`h4`):** `Manrope`, tight tracking (`-0.035em`), `line-height: 1.05`, color `--ink` (`#4a4a8a`), bold (`700`–`800`).
- **Body & UI:** `Figtree`, color `--foreground` (`#44484a`), comfortable readable sizing (`15px`–`16px` in forms/cards).
- **Eyebrow labels:** Uppercase `11px`–`12px`, `letter-spacing: 0.16em`, semibold `600`, `--muted-foreground` (`#5d6569`).
- **Email-safe font stacks:** `'Manrope', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif` (headings) and `'Figtree', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif` (body).

## 3. Branding Assets (`src/components/site/Logo.tsx`)

- **Wordmark:** Lowercase **`pawgangs.`** (`font-display`, extra-bold `800`, `tracking-[-0.07em]`), with the trailing `.` colored in warm peach (`--accent`, `#fdbd9b`).
- **Mark (`PawMark`):** Circular warm peach badge (`#fdbd9b`) with deep indigo paw (`#3a3a76`). In HTML emails (where Gmail strips inline `<svg>`), the header renders the circular `#fdbd9b` mark + lowercase `pawgangs.` wordmark in `#fefaf1` on `#4a4a8a` indigo with `#fdbd9b` accent dot so it renders reliably across Gmail, Outlook, and Apple Mail without external image blocking.

## 4. Visual Language (`src/components/ui/button.tsx`, `src/styles.css`)

- **Rounded geometry:** Generous radii (`16px` cards, `12px` buttons/inputs).
- **Primary CTA:** Deep indigo `#4a4a8a` fill with warm white `#fefaf1` text, `font-weight: 600`, `12px` border radius.
- **Warm, uncluttered hierarchy:** Cream canvas (`#fef6e7`), crisp warm-white card (`#fffdf9`), subtle `#e8d9be` borders, generous whitespace, and clear single primary action.
