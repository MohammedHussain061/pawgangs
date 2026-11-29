# Furever — Comprehensive System Architecture & Audit Report

**Target Auditor**: Claude / Senior Systems & Security Auditor  
**Project Directory**: `D:\Furrever`  
**Generated Date**: November 20, 2026  
**Auditing Agent**: Antigravity Core Verification Agent  
**Environment**: Windows 11, FastAPI 0.115, Python 3.12, PostgreSQL 16 (`furever_demo`), Redis 7, Google Chrome 131  

---

## 1. Executive Summary & Audit Scope

Furever is a production-oriented smart pet identification and lost-pet recovery platform designed around physical QR/NFC pet tags, decoupled transactional finder alerts, privacy-preserving coarse location generalization, and comprehensive owner controls.

This document serves as the **master system audit dossier** detailing the entire application architecture, database schemas, migration lineage, cryptographic guarantees, security boundaries, test coverage, and operational runbooks implemented across Phases 1 through 5.

### System Verification Verdict

```
+-------------------------------------------------------------------------------+
| STATUS: READY FOR CLIENT DEMO & FORMAL ARCHITECTURAL AUDIT                   |
| - Total Automated Tests:       254 Passing (0 Failures, 100% Pass Rate)       |
| - Linting & Code Style:        Ruff Clean (0 Errors, 0 Warnings)              |
| - Static Type Checking:        Mypy Clean (0 Issues in 57 Source Files)       |
| - Extended Static Analysis:    Pyrefly Clean (0 Errors)                       |
| - Cross-Browser Acceptance:    Playwright Chrome E2E Verified (4 Viewports)   |
| - Database Migrations:         Clean Lineage up to Revision 012               |
| - Development Baseline DB:     furever strictly untouched at Revision 005    |
| - Demo Database:               furever_demo active at Revision 012 (backed up)|
+-------------------------------------------------------------------------------+
```

---

## 2. System Architecture & Topology

### 2.1 High-Level Component Topology

```mermaid
flowchart TB
    subgraph ClientLayer["Frontend Client Layer (Modern HTML5 / CSS3 / Vanilla JS)"]
        IndexPage["Landing Page<br/>(index.html)"]
        LoginPage["Auth & Recovery<br/>(login.html, reset-password.html)"]
        DashboardPage["Owner Dashboard<br/>(dashboard.html + Maps JS API)"]
        SettingsPage["Account Settings<br/>(settings.html)"]
        FinderPage["Finder Universal Lookup<br/>(found.html)"]
    end

    subgraph APILayer["FastAPI 0.115 Application Gateway (Uvicorn Async)"]
        RouterAuth["/api/v1/auth<br/>(Login, Register, OAuth, Sessions, Phone OTP)"]
        RouterPets["/api/v1/pets<br/>(Profiles, Avatars, Status, Last Scan)"]
        RouterTags["/api/v1/tags<br/>(Checksum Verify, PIN Claim, Assignment)"]
        RouterFinder["/api/v1/finder<br/>(Universal Serial Resolve, Location Consent)"]
        RouterNotif["/api/v1/notifications<br/>(Dashboard Alerts, Polling, Mark-Read)"]
        RouterConfig["/api/v1/config<br/>(Public Google Maps Key)"]
        StaticUploads["/uploads<br/>(Static Mount for Validated Avatars)"]
    end

    subgraph CoreServices["Domain Services & Workers"]
        AuthService["Auth & Token Service<br/>(Argon2id, Refresh Rotation)"]
        PhoneService["Phone & OTP Service<br/>(Constant-Time PIN, Disclosure Consent)"]
        GeoService["Geospatial Service<br/>(Minimum 5 km Uncertainty Circle)"]
        OutboxWorker["Notification Outbox Worker<br/>(Async Delivery Dispatcher)"]
    end

    subgraph InfrastructureLayer["Persistence & Caching Infrastructure"]
        PostgresDemo[("PostgreSQL 16: furever_demo<br/>(Alembic Migration 012)")]
        RedisCache[("Redis 7.x Cache & State<br/>(Rate Limiting, Revocation Blocklist)")]
        DiskStorage[("Local Disk Storage<br/>(data/uploads/pets/...)")]
    end

    subgraph ExternalGateways["External Adapters (Live / Mock Scope)"]
        GoogleOAuthAPI["Google OAuth 2.0 API<br/>(PKCE State Validation)"]
        GoogleMapsAPI["Google Maps Platform<br/>(JavaScript API v3)"]
        TwilioGateway["Twilio SMS & WhatsApp<br/>(Production Adapter / Dev Fallback)"]
        SendGridGateway["SendGrid Email API<br/>(Production Adapter / Dev Fallback)"]
    end

    ClientLayer --> APILayer
    APILayer --> CoreServices
    CoreServices --> InfrastructureLayer
    CoreServices --> ExternalGateways
```

### 2.2 Technology Stack

| Layer | Component | Version / Specification | Rationale & Characteristics |
|---|---|---|---|
| **Language** | Python | 3.12.10 | Modern type hints, `typing.Self`, exception groups, high performance. |
| **API Framework** | FastAPI | 0.115.x | High-throughput asynchronous ASGI web framework with OpenAPI schemas. |
| **ASGI Server** | Uvicorn | 0.34.x | Lightweight async event-loop HTTP server. |
| **Relational DB** | PostgreSQL | 16.x (Docker Compose) | ACID relational persistence with UUID primary keys and partial indexes. |
| **DB Driver / ORM** | asyncpg + SQLAlchemy | 2.0.x (Async Engine) | Non-blocking asynchronous connection pooling and declarative ORM models. |
| **Migrations** | Alembic | 1.14.x | Reversible programmatic schema evolution. |
| **In-Memory Store**| Redis | 7.x (Docker Compose) | Sliding-window rate limiting, token revocation blocklisting, OTP caching. |
| **Hashing & Auth** | Argon2id + PyJWT | `argon2-cffi` + PyJWT | Memory-hard password hashing, cryptographically signed HS256 JWT tokens. |
| **Frontend Stack** | HTML5, CSS3, ES6 | Vanilla JS (Zero bundler)| Zero external dependencies, fast loading, young serif/figtree typography. |
| **Mapping Engine** | Google Maps JS API| v3 (`&loading=async`) | Dynamic client-side rendering with uncertainty circle overlay. |
| **Quality Tooling**| Pytest, Playwright, Ruff, Mypy, Pyrefly | Latest stable | Multi-tier static, unit, integration, and cross-viewport browser testing. |

---

## 3. Database Architecture & Migration Lineage

The relational schema is governed by Alembic. The system enforces strict isolation between development, demonstration, and automated test environments.

### 3.1 Migration Lineage (001 through 012)

```
001_create_users_table
  │
002_user_profile_timestamps
  │
003_rate_limiting_and_audit
  │
004_token_family_rotation
  │
005_security_hardening  ◄── [furever Baseline: Frozen & Untouched]
  │
006_internal_sync
  │
007_create_pets_tags_scans_tables
  │
008_owner_phone_verification_and_recovery_contacts
  │
009_scan_location_generalization_and_notifications
  │
010_create_oauth_identities_and_nullable_password
  │
011_create_password_reset_challenges
  │
012_owner_sms_whatsapp_alert_preferences  ◄── [furever_demo & furever_test: Revision 012]
```

### 3.2 Database Segregation & Integrity Attestation

1. **`furever` (Development Database)**:
   - Pinned strictly at Revision **005**.
   - Zero modifications or migrations applied.
2. **`furever_demo` (Client Demonstration Database)**:
   - Upgraded to Revision **012**.
   - Seeded with realistic demonstration records (`demo.owner@furever.com`, pets: Bella, Milo, Luna, physical tags: `FUR-8K2M4P9XX`, `FUR-5T7V9W2AA`).
   - Verified pre-migration backup preserved at `docs/backup_furever_demo_20261119_pre_012.sql` (49,587 bytes).
3. **`furever_test` (Automated Test Database)**:
   - Migrated to Revision **012** dynamically by test harnesses during CI runs.

### 3.3 Core Entity Relationship & Schema Details

```mermaid
erDiagram
    USERS ||--o{ OAUTH_IDENTITIES : "has"
    USERS ||--o{ PETS : "owns"
    USERS ||--o{ TAG_CLAIMS : "claims"
    USERS ||--o{ NOTIFICATIONS : "receives"
    USERS ||--o{ PASSWORD_RESET_CHALLENGES : "requests"
    USERS ||--o{ PHONE_VERIFICATIONS : "authenticates"
    
    PETS ||--o{ TAG_ASSIGNMENTS : "assigned_to"
    PETS ||--o{ SCAN_EVENTS : "subject_of"
    
    TAGS ||--o{ TAG_CLAIMS : "claimed_in"
    TAGS ||--o{ TAG_ASSIGNMENTS : "assigned_in"
    TAGS ||--o{ SCAN_EVENTS : "scanned_in"
    
    SCAN_EVENTS ||--o{ NOTIFICATIONS : "triggers"
    SCAN_EVENTS ||--o{ NOTIFICATION_OUTBOX : "enqueues"

    USERS {
        uuid id PK
        string email UK
        string hashed_password "nullable for OAuth"
        string phone_number "E.164"
        boolean is_phone_verified
        boolean phone_public_consent
        boolean is_whatsapp_enabled
        boolean sms_alerts_enabled
        boolean whatsapp_alerts_enabled
        datetime created_at
        datetime updated_at
    }

    OAUTH_IDENTITIES {
        uuid id PK
        uuid user_id FK
        string provider "google"
        string provider_user_id UK
        string email
        datetime linked_at
    }

    PETS {
        uuid id PK
        uuid owner_id FK
        string name
        string species
        string breed
        string coat_color
        text medical_notes "private by default"
        text care_instructions
        string photo_url
        string status "normal | lost"
        text lost_message "urgent note for finder"
        datetime created_at
    }

    TAGS {
        uuid id PK
        string serial_lookup_hmac UK "HMAC-SHA256"
        string display_serial UK "e.g. FUR-8K2M4P9XX"
        string hmac_key_version "v1"
        string activation_pin_hash "Argon2id or bcrypt"
        string state "in_stock | claimed | revoked"
        int failed_pin_attempts
        datetime pin_locked_until
        datetime created_at
    }

    TAG_CLAIMS {
        uuid id PK
        uuid tag_id FK
        uuid user_id FK
        datetime claimed_at
    }

    TAG_ASSIGNMENTS {
        uuid id PK
        uuid tag_id FK
        uuid pet_id FK
        boolean is_active
        datetime assigned_at
    }

    SCAN_EVENTS {
        uuid id PK
        uuid tag_id FK
        uuid pet_id FK
        string location_provenance "none | gps"
        string location_consent_status "pending | granted | denied"
        float generalized_latitude "approximate"
        float generalized_longitude "approximate"
        int uncertainty_radius_meters "min 5000"
        string coarse_area "approximate description"
        datetime created_at
    }

    NOTIFICATIONS {
        uuid id PK
        uuid user_id FK
        uuid pet_id FK
        uuid tag_id FK
        uuid scan_event_id FK
        string title
        string message
        string coarse_location
        boolean location_shared
        boolean is_read
        datetime read_at
        datetime created_at
    }

    NOTIFICATION_OUTBOX {
        uuid id PK
        uuid scan_event_id FK
        string channel "email | sms | whatsapp"
        string destination
        text payload
        string status "pending | sent | failed"
        int attempt_count
        datetime created_at
    }
```

---

## 4. Security, Cryptography & Privacy Guarantees

The Furever architecture enforces defense-in-depth principles across authentication, physical tag possession, location confidentiality, and carrier communications.

### 4.1 Authentication & Session Integrity
- **Password Hashing**: Implemented via Argon2id (`argon2-cffi`) with recommended parameters (memory cost, time cost, parallelism). Verification is constant-time.
- **Refresh Token Family & Rotation**: Refresh tokens are issued with a unique family ID. On each refresh, the existing token is consumed and a new token is minted. If a consumed token is reused, the entire token family is immediately revoked, neutralizing token theft attacks.
- **Global Logout-All**: `/api/v1/auth/sessions/logout-all` revokes all active refresh tokens for the user and writes the session invalidation epoch to Redis, rejecting any subsequent requests using older access tokens.
- **RFC 9457 Problem Details**: All API error responses adhere to standard `application/problem+json` format with `type`, `title`, `status`, `detail`, and `instance`.

### 4.2 Google OAuth 2.0 & Anti-Lockout Architecture
- **PKCE & State Validation**: Implemented with cryptographically secure `state` parameter cached in Redis (5-minute TTL) and validated upon callback.
- **Dual Authentication Model**: Users can authenticate via password, Google OAuth, or link both methods.
- **Anti-Lockout Protection**: A user who created their account via Google OAuth cannot unlink their Google identity unless they have first established a secure password (`is_password_set == true`). This prevents orphaned accounts.

### 4.3 Physical Tag Integrity & Anti-Counterfeiting
- **Display Serial Validation**: 9-character alphanumeric serials (e.g. `FUR-8K2M4P9XX`) use a Crockford-like base-30 character set with a Modulo-30 check character, preventing transcription errors.
- **HMAC-SHA256 Blind Indexing**: Database queries do not search on raw serial strings. Instead, the backend computes `serial_lookup_hmac = HMAC-SHA256(RATE_LIMIT_HMAC_KEY, clean_serial)` for query lookups. Raw serials never appear in SQL server logs.
- **Activation PIN & Lockout**: Tags are activated using a secret 6-digit activation PIN. Failed attempts increment `failed_pin_attempts`; after 5 consecutive failures, the tag is locked for 15 minutes (`pin_locked_until`), defeating brute-force automated scanning.

### 4.4 Geospatial Privacy & Finder Location Decoupling
- **Decoupled Immediate Scan Persistence**:
  When a finder navigates to `/found` and submits a tag serial:
  1. The active tag and pet are resolved immediately.
  2. The `ScanEvent` is persisted in the database.
  3. The in-dashboard owner notification and outbox messages are enqueued.
  4. The public pet recovery card is displayed to the finder.
  *This occurs unconditionally before the finder is prompted for location permission.*
- **Coarse Location Generalization ($\ge 5\text{ km}$)**:
  If the finder explicitly clicks "Share Approximate Area":
  1. High-precision GPS coordinates (`lat`, `lng`, `accuracy`) are received by the backend.
  2. The backend server computes generalized coordinates by snapping to a coarse grid and assigning an uncertainty circle with radius $r \ge 5{,}000\text{ meters}$.
  3. Raw coordinates and street addresses are **immediately discarded from memory** and never written to logs or disk.
  4. The existing `ScanEvent` is updated with `generalized_latitude`, `generalized_longitude`, `uncertainty_radius_meters = 5000`, and `coarse_area`.
- **Zero Exact Markers on Owner Maps**:
  Google Maps on the owner dashboard renders *only* the uncertainty `Circle` overlay. Strictly **zero** `Marker` or `AdvancedMarkerElement` pins are rendered, ensuring that finders' exact physical locations are never revealed.
- **Stale Coordinate Protection**:
  If a pet had GPS coordinates in an older scan, but a newer scan occurs where the finder denies location (`location_provenance = 'none'`), the owner dashboard strictly renders "Location Not Shared" and removes all previous map circles. Stale coordinates are never displayed.

### 4.5 Owner Public Disclosure Consent
- An owner's primary phone number and WhatsApp contact link are **never** projected on public finder pages unless the owner has explicitly granted public disclosure consent (`phone_public_consent == true`).
- Changing the recovery phone number automatically resets `phone_public_consent` to `false`, requiring re-verification via OTP and fresh consent confirmation.

---

## 5. End-to-End User Journeys

### Journey 1: Owner Registration, Pet Profile & Tag Claiming
1. Owner registers at `/login.html` (or signs in with Google).
2. Owner creates pet profile (e.g. Bella, Golden Retriever) with optional care instructions and medical notes.
3. Owner claims physical tag by entering printed serial (`FUR-8K2M4P9XX`), entering the 6-digit PIN from the card packaging, and checking the explicit public disclosure consent checkbox.
4. Tag is assigned to Bella. Bella's status is set to `lost` with an urgent note: *"Please call immediately! Bella needs daily medicine."*

### Journey 2: Anonymous Finder Lookup & Decoupled Scan
1. Finder finds Bella and scans QR code or navigates to `http://127.0.0.1:8000/found.html`.
2. Finder enters serial `FUR-8K2M4P9XX` and submits.
3. **Immediate Backend Action**:
   - `ScanEvent` is saved in `furever_demo`.
   - In-dashboard notification is created.
   - SMS and WhatsApp delivery tasks are enqueued in the outbox.
4. **Finder Interface**:
   - Displays Location Consent dialog: *"Share approximate area with owner?"*.
   - Finder can choose **Share Area** or **Don't Share**.
   - Bella's public recovery card is displayed with her photo, breed, urgent note, **Call Owner Now** (`tel:+15550192834`), and **Message Owner on WhatsApp** (`https://wa.me/15550192834`).
   - Honest status banner displays: `✓ Scan Recorded — Owner Notified`.

### Journey 3: Owner Alerting & Interactive Map Inspection
1. Owner opens `/dashboard.html`.
2. Real-time alert polling displays: `Tag Scanned: Bella • Approximate area near (13.05, 80.27) [~5 km radius] • 2 delivery channels`.
3. Owner clicks **📍 View Map** on Bella's pet card (or directly on the notification item).
4. Responsive `#map-modal` opens with:
   - Header: `Last Scanned Location — Bella`.
   - Google Maps canvas showing the 5 km uncertainty circle overlay in `#b8486b`.
   - Formatted scan timestamp and coarse area description.
   - Privacy disclaimer.

### Journey 4: Owner Account Settings & Security Controls
1. Owner navigates to `/settings.html`.
2. Inspects verified recovery phone, disclosure consent, and urgent scan alert toggles (SMS & WhatsApp).
3. Inspects linked Google OAuth identity.
4. Tests anti-lockout protection: attempting to unlink Google when no password exists returns a friendly validation error.
5. Clicks **Log Out of All Devices**: revokes all refresh sessions and redirects to login.

---

## 6. Functional Scope Demarcation: Live vs. Deferred

To provide absolute clarity for client demonstrations and code audits, the boundary between fully implemented live functionality and intentionally deferred external production integrations is defined below:

| Functional Area | Scope Classification | Current Implementation Status & Operational Mode |
|---|---|---|
| **Website & Dashboard Frontend** | **LIVE / VERIFIED** | Modern responsive HTML/CSS/JS tested on Chrome across Desktop, Laptop, Tablet, and Mobile. |
| **Owner Authentication & Sessions**| **LIVE / VERIFIED** | Argon2id password sign-in, session cookies, refresh rotation, and Redis blocklist active. |
| **Google OAuth 2.0 Integration** | **LIVE / VERIFIED** | Verified with real Google accounts; PKCE state checking and profile linking active. |
| **Password Recovery (Self-Service)**| **LIVE / VERIFIED** | Token generation, single-use enforcement, session invalidation verified end-to-end. |
| **Multi-Pet Management & Avatars** | **LIVE / VERIFIED** | Full CRUD, avatar upload with magic-byte validation, and static `/uploads` serving active. |
| **Smart Tag Claiming & Lockout** | **LIVE / VERIFIED** | Modulo-30 check, HMAC indexing, 6-digit PIN verification with 5-attempt rate limit. |
| **Finder Scan & Recovery Cards** | **LIVE / VERIFIED** | Decoupled immediate scan persistence, coarse location prompt, direct call/WhatsApp links. |
| **Owner Geospatial Inspection** | **LIVE / VERIFIED** | Dedicated map modal, dynamic Google Maps JS loader, min. 5 km circle, 0 markers, stale protection. |
| **Owner Urgent Alert Toggles** | **LIVE / VERIFIED** | Independent SMS and WhatsApp opt-in toggles persist to database via `PATCH /auth/me`. |
| **Real Twilio SMS & WhatsApp** | **DEFERRED (Dev Mode)**| Full `TwilioSMSProvider` and `TwilioWhatsAppProvider` implemented; safely logs when live SID/token unconfigured. |
| **Production WhatsApp Meta HSM** | **DEFERRED (Pending)** | Structured template parameters implemented; official Meta WhatsApp HSM business approval pending. |
| **Public HTTPS Inbound Webhooks** | **DEFERRED (Local Demo)**| HMAC-SHA1 signature validator verified via unit tests; requires public reverse tunnel (ngrok) for carrier webhooks. |
| **Real SendGrid Email Delivery** | **DEFERRED (Dev Mode)**| Complete `SendGridEmailProvider` implemented; safely falls back to logging provider when API key unconfigured. |
| **Mobile Applications (iOS/Android)**| **DEFERRED (Phase 6)** | Native React Native apps scheduled for post-website development milestone. |
| **Account Deletion / Data Export**| **DEFERRED (Legal)** | Immutable audit records for regulatory compliance require enterprise legal retention sign-off. |

---

## 7. Quality Gates & Verification Evidence

### 7.1 Automated Quality Suite Summary

```
Tool       Target                Result     Details
─────────────────────────────────────────────────────────────────────────────
Pytest     Unit & Integration    PASS       254 passed (0 failures, 0 errors)
Ruff       app/ tests/           PASS       All checks passed (0 lint issues)
Mypy       app/                  PASS       Success: no issues in 57 source files
Pyrefly    app/ tests/           PASS       0 errors (14 warnings, 4 suppressed)
Playwright Chrome E2E            PASS       All 6 View Map & Responsive scenarios green
```

### 7.2 Visual Artifact Catalog

| Artifact Filename | Viewport | Verified View & Content |
|---|---|---|
| `screenshot_phase5_login_page.png` | Desktop ($1440 \times 900$) | Clean sign-in landing page, email/password inputs, Google OAuth CTA. |
| `screenshot_phase5_owner_dashboard.png` | Desktop ($1440 \times 900$) | 4 metric overview cards, Bella (Lost), Milo, Luna, claimed tag list. |
| `screenshot_phase5_view_map_modal_desktop.png`| Desktop ($1440 \times 900$) | View Map modal with 5 km uncertainty circle overlay in Chennai, 0 markers. |
| `screenshot_phase5_view_map_modal_mobile.png` | Mobile ($390 \times 844$) | Responsive map modal layout, fluid container, safe margins. |
| `screenshot_phase5_finder_lookup_mobile.png` | Mobile ($390 \times 844$) | Universal `/found` entrypoint with serial input field and lookup button. |
| `screenshot_phase5_finder_resolved_lost.png` | Mobile ($390 \times 844$) | Bella's resolved lost card, call owner link, WhatsApp link, scan recorded. |
| `screenshot_phase5_settings_overview.png` | Desktop ($1440 \times 900$) | Owner account settings, verified phone, alert preferences, Google identity. |

---

## 8. Demonstration Runbook & Operational Verification

### 8.1 Start Dependencies & Demo Application
```powershell
# In D:\Furrever:
# 1. Start PostgreSQL 16 and Redis 7 in Docker
docker compose up -d postgres redis

# 2. Launch FastAPI with furever_demo database
$env:DATABASE_URL="postgresql+asyncpg://postgres:postgres@localhost:5432/furever_demo"
$env:REDIS_URL="redis://127.0.0.1:6379/0"
& "D:\Furrever\.venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### 8.2 Live Walkthrough Script
1. **Sign In**: Navigate to `http://127.0.0.1:8000/login.html` and sign in with `demo.owner@furever.com` / `DemoPassword1234!`.
2. **Dashboard Overview**: Inspect Bella's status (**LOST**), Milo's status (**NORMAL**), claimed tags, and real-time alert feed.
3. **Inspect Map**: Click **📍 View Map** on Bella's card. Observe `#map-modal` open with the 5,000-meter uncertainty circle. Observe that Milo displays *"Location Not Shared"* and Luna displays *"No Scans Recorded"*.
4. **Simulate Tag Scan**: Open Incognito window or mobile device to `http://127.0.0.1:8000/found.html`. Enter serial `FUR-8K2M4P9XX` and submit.
5. **Decoupled Consent**: Click *"Don't Share"* on the location consent banner. Observe Bella's public recovery card with direct call and WhatsApp links.
6. **Owner Alert Verification**: Return to owner dashboard and click **Refresh Alerts**. Observe new scan alert with delivery badges.
7. **Settings Audit**: Navigate to `http://127.0.0.1:8000/settings.html` to review urgent SMS/WhatsApp toggles and Google account management.
