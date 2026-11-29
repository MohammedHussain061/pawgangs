# Pawgangs — Complete Checkout, Order Persistence & Razorpay Integration

**Project:** Pawgangs (internal identifiers: Furrever / Furever)

**Project root:** `D:\Furrever`

**Backend:** `D:\Furrever\backend`

**Target frontend:** `D:\Furrever\frontend-upstream`

**Original frontend:** `D:\Furrever\frontend` (rollback copy — do not modify)

**Documentation:** `D:\Furrever\docs`

## 1. Objective

Implement a complete, secure checkout and payment lifecycle by integrating the existing React frontend with the existing FastAPI commerce backend.

The target experience must support:

1. Checkout delivery information.
2. Cart item, quantity and removal controls.
3. Authoritative server-side pricing.
4. Persistent PostgreSQL order creation.
5. Razorpay server-side order creation.
6. Payment signature verification.
7. Razorpay webhook handling.
8. Order/payment status reconciliation.
9. Order confirmation in the frontend.
10. A safe local mock-payment mode when Razorpay credentials are unavailable.

Do not simply replace the existing mock payment button with another mock handler.

Inspect the existing architecture first and implement the actual missing pieces.

## 2. Mandatory safeguards

Preserve these project decisions:

- Keep FastAPI, SQLAlchemy async, PostgreSQL and the existing backend architecture.
- Keep React 19, TanStack Start/Router, Vite and Nitro/Cloudflare Workers.
- Preserve existing designs, components, routes and responsiveness.
- Preserve all existing `furrever` internal identifiers, table names and service names unless a documented technical necessity exists.
- Keep `frontend` untouched for rollback.
- Keep Supabase migration and cloud cutover paused.
- Do not enable production payments.
- Keep `COMMERCE_CHECKOUT_ENABLED=false` by default.
- Do not place payment secrets in frontend environment variables.
- Do not implement SMS or email pet-alert providers.
- Keep WhatsApp as the only external pet-alert channel and preserve in-app notifications.
- Do not send order-confirmation emails unless a separately approved email requirement exists. Prefer existing in-app notification infrastructure for authenticated users.
- Never log card details, OTPs, API secrets, signatures or access tokens.

Inspect `git status` before editing. Preserve unrelated existing modifications.

Do not execute destructive database operations, reset databases, drop tables, truncate records or run unapproved migrations.

## 3. Phase 1 — Full commerce codebase audit

Inspect the actual implementation before writing code.

### Backend

Inspect at minimum:

- `backend/app/modules/commerce/`
- Commerce routers, services and schemas.
- Product and product-variant models.
- Cart and cart-item models.
- Order and order-item models.
- Payment models and provider abstractions.
- Alembic migration history.
- Commerce configuration and settings.
- Existing payment provider implementations.
- Existing webhook infrastructure.
- Notification outbox/event services.
- Relevant backend tests.

Search for:

- `COMMERCE_CHECKOUT_ENABLED`
- `PAYMENT_PROVIDER`
- `RAZORPAY`
- `PaymentProvider`
- `create_order`
- `initiate_payment`
- `verify_payment`
- `webhook`
- `order_items`
- `payments`

### Frontend

Inspect:

- `frontend-upstream/src/routes/checkout.tsx`
- `frontend-upstream/src/lib/api/commerce.ts`
- `frontend-upstream/src/lib/api/client.ts`
- Cart hooks and cart actions.
- Product and variant types.
- Catalogue and product-detail routes.
- Order details route.
- Existing checkout-related tests.

Determine exactly what exists and what is missing.

Do not create duplicate order models or payment services if the backend already has suitable abstractions.

Produce a brief internal implementation plan before editing.

## 4. Phase 2 — Product and pricing authority

All prices must originate from backend product and variant records.

The frontend must never determine the amount payable.

For each order line:

- Resolve the selected product and variant against actual database records.
- Validate that the product is published and purchasable.
- Validate that the selected variant is active and belongs to the selected product.
- Validate quantity is at least 1 and within reasonable configured limits.
- Use the database's authoritative unit price.
- Persist a product/variant description snapshot and the authoritative price for the order.
- Handle unavailable products, disabled variants and insufficient stock according to existing commerce rules.

**Important pricing requirements:**

The displayed example is ₹2,499 per collar, with free delivery and taxes included.

However:

- Do not hardcode ₹2,499 in the backend.
- Use the actual active variant price.
- Do not accept frontend subtotal, tax, shipping or total as authoritative input.
- Calculate every monetary amount using integer minor units (paise), never floating-point arithmetic.
- Apply existing tax configuration consistently.
- Do not add GST twice if catalogue prices already include tax.
- Preserve the inclusive-tax display when supported by the actual configured pricing model.
- Shipping must use the existing configuration. If zero shipping is configured, display Free.

The order response must return the backend-computed price breakdown.

## 5. Phase 3 — Checkout payload and validation

Design the checkout request against the actual product and cart models.

Expected logical information:

**Delivery details**

- Full name.
- Indian mobile number.
- Email address.
- House number, street and area.
- City.
- State.
- Six-digit Indian PIN code.

**Order items**

- Product or variant identifier/SKU.
- Quantity.

**Payment preference**

- `upi`
- `card`
- `netbanking`
- `wallet`

Validate on the backend:

- Required fields are not empty.
- Full name has a reasonable length.
- Indian mobile number is valid under the project's chosen normalization rule.
- Email is valid.
- Address fields have reasonable length limits.
- PIN code contains exactly six digits.
- Payment preference belongs to the supported enumeration.
- Every submitted variant exists and is purchasable.
- Quantities are positive integers within permitted limits.

Do not trust any price or total included by the browser.

Do not accept client-supplied shipping or tax amounts as authoritative.

### Authentication and guest checkout

Inspect existing cart authentication and order ownership behaviour.

Support both:

1. An authenticated user with `user_id` attached to the order.
2. A guest customer associated with validated customer email and mobile information, if the existing architecture can support it securely.

For guest checkout:

- Do not expose order details by predictable order ID alone.
- Use a secure, high-entropy checkout access credential or equivalent ownership mechanism.
- Store only its hash when persistence is required.
- Never expose a payment secret or privileged backend token.
- Protect guest order status and payment verification requests.
- Avoid creating unauthenticated order endpoints that allow unauthorized order access.

If secure guest checkout requires substantial schema or architectural changes, document the gap before implementing an unsafe shortcut.

## 6. Phase 4 — PostgreSQL order persistence

Inspect the existing database schema and migration history.

Reuse existing tables wherever possible.

The intended persisted information includes:

**Order**

- Internal order ID.
- User ID when authenticated.
- Guest customer information when permitted.
- Order reference.
- Order status.
- Currency.
- Subtotal in minor units.
- Shipping amount.
- Tax amount and tax treatment.
- Final amount.
- Delivery details.
- Creation and update timestamps.

**Order items**

- Order ID.
- Product and variant references.
- Product/variant name snapshot.
- SKU or other stable identifier.
- Unit price in minor units.
- Quantity.
- Line total.

**Payment**

- Order ID.
- Payment provider.
- Provider order ID.
- Provider payment ID when available.
- Payment status.
- Amount and currency.
- Payment method.
- Verification/capture timestamps.
- Provider metadata needed for reconciliation.

Use the existing models and equivalent fields where they already exist.

Add database constraints and indexes where needed, especially for unique provider order IDs, provider payment IDs and webhook event IDs.

Implement transactions so that order and order-line persistence is atomic.

Prevent duplicate order creation through an appropriate idempotency strategy.

### Database migration safeguard

If the existing schema cannot support the implementation:

1. Create a narrowly scoped Alembic migration file.
2. Include a downgrade path.
3. Explain exactly which tables or columns need to change.
4. Do not apply the migration.
5. Do not modify the database revision of `furever_local_dev`, `furever_test` or `furever_demo`.

Return the migration requirement separately for controlled approval.

## 7. Phase 5 — Payment provider architecture

Preserve the existing provider-independent payment abstraction.

Implement or complete a Razorpay provider without coupling core order services directly to Razorpay SDK internals.

The provider should support:

- Create provider order.
- Verify checkout payment signature.
- Fetch/reconcile payment status when needed.
- Verify webhook signatures.
- Process provider events safely.

Use server-side HTTP calls with credentials supplied only through backend settings.

Official Razorpay references:

- Orders API: https://razorpay.com/docs/api/orders/create/
- Standard Checkout integration: https://razorpay.com/docs/payments/payment-gateway/web-integration/standard/integration-steps/
- Webhook validation: https://razorpay.com/docs/webhooks/validate-test/

### Razorpay order creation

Use the server-computed final amount.

Convert rupees to paise exactly.

Create the Razorpay order with:

- `amount` in paise.
- `currency="INR"`.
- A unique receipt within Razorpay's documented length limit.
- Minimal order reference notes.

Use backend credentials:

- `RAZORPAY_KEY_ID`
- `RAZORPAY_KEY_SECRET`

Return to the frontend only the information required to open Razorpay Checkout, such as:

- Provider order ID.
- Public key ID.
- Amount.
- Currency.
- Internal order reference.
- Other provider-supported checkout information.

Never return the key secret.

Do not trust a browser-supplied amount, provider order ID or internal order reference without validating its relationship to the persisted order.

### Payment methods

Preserve the UI tiles:

- UPI
- Card
- Netbanking
- Wallet

Confirm the actual Razorpay Standard Checkout configuration supports the intended method preferences.

Treat the selected method as a validated preference, not proof that the corresponding payment occurred.

Do not falsely promise that a method is available when provider configuration or account settings do not support it.

## 8. Phase 6 — Payment signature verification

Implement an authenticated or securely guest-authorized verification endpoint.

Expected logical payload:

- `razorpay_order_id`
- `razorpay_payment_id`
- `razorpay_signature`

Requirements:

1. Locate the persisted internal order.
2. Retrieve its Razorpay order ID from the database.
3. Confirm the submitted Razorpay order ID matches the stored provider order ID.
4. Generate the expected HMAC-SHA256 signature using the stored order ID, payment ID and server-only Razorpay key secret.
5. Compare signatures using constant-time comparison.
6. Reject invalid signatures.
7. Reject mismatched amounts, currencies, orders or payments.
8. Check actual payment status with Razorpay when required.
9. Only transition the order to `paid` when the configured capture/verification policy confirms successful payment capture.
10. Make repeated verification requests idempotent.
11. Never trust the frontend's claimed payment success state.

For the standard Checkout callback, the signature input is the server-stored Razorpay order ID concatenated with `|` and the Razorpay payment ID.

Do not use an untrusted browser-supplied order ID as the authority for signature generation.

## 9. Phase 7 — Razorpay webhook endpoint

Implement a dedicated public webhook endpoint using the existing backend routing conventions.

Requirements:

- Read and preserve the original raw HTTP request bytes.
- Validate `X-Razorpay-Signature` using HMAC-SHA256 and `RAZORPAY_WEBHOOK_SECRET`.
- Validate the signature before parsing or acting on the JSON payload.
- Use constant-time signature comparison.
- Reject invalid signatures.
- Process duplicate webhook deliveries idempotently.
- Use Razorpay's unique event identifier when available.
- Handle events arriving out of order.
- Persist webhook processing state if the existing schema supports it.
- Do not let webhook replays duplicate payment or order updates.
- Handle provider failures and retries safely.
- Return suitable HTTP responses so Razorpay can retry transient failures.

Handle the relevant captured/paid, failed and other required payment lifecycle events based on the existing payment model.

Do not mark an order paid merely because a browser callback or an unsigned webhook claims success.

Preserve audit information without storing secrets or unnecessary sensitive data.

Razorpay webhook signatures must be verified against the original raw request body, not a re-serialized parsed JSON object.

## 10. Phase 8 — Safe local payment test mode

Implement a separate mock/test payment provider for development.

Requirements:

- It must not require Razorpay credentials.
- It must be impossible to enable in production.
- It must require explicit development-mode configuration.
- It must clearly identify simulated payments as test payments.
- It must not pretend to create real Razorpay orders.
- It must not mark a real Razorpay transaction as paid.
- It must support success, failure and cancellation test scenarios.
- It must use the same order validation and persistence paths as the actual checkout flow.
- It must support idempotency and ownership checks.
- It must not expose an endpoint that lets anonymous clients mark arbitrary orders as paid.

Use distinct payment-provider metadata such as `mock` or an equivalent explicit test marker.

Do not change the default configuration.

Real checkout must remain disabled unless explicitly enabled with appropriate credentials and environment configuration.

If the existing provider architecture can support a mock provider cleanly, use that abstraction instead of introducing a parallel code path.

## 11. Phase 9 — Frontend checkout integration

Modify:

`frontend-upstream/src/routes/checkout.tsx`

Use the existing API client and commerce module.

Preserve the collaborator's current design and component structure.

### Delivery form

Connect all seven delivery fields to controlled state and backend validation.

Display clear inline errors.

Prevent duplicate submissions.

Show loading state during order creation and payment processing.

### Cart summary

Wire:

- Increase quantity.
- Decrease quantity.
- Remove item.
- Recalculate visible estimated totals.
- Refresh from the authoritative backend response before payment.

The frontend estimate is only for presentation. The final backend quote is authoritative.

Do not clear the cart until payment is confirmed according to the backend payment lifecycle.

### Payment method selection

Wire all four method tiles to validated state.

Ensure the selected method is passed to the backend where supported and handled appropriately by Razorpay Checkout.

### Pay button

For Razorpay:

1. Request backend order creation.
2. Receive persisted internal order and Razorpay provider order details.
3. Open the actual Razorpay Checkout window/script.
4. Handle success, failure and dismissal.
5. Send the Razorpay callback fields to the backend verification endpoint.
6. Query or refresh order status if webhook confirmation is pending.
7. Show confirmation only after the backend confirms paid status.
8. Clear the cart after confirmed payment.
9. Display the internal order reference.

Never mark an order paid exclusively in frontend state.

For mock mode:

- Display an explicit test-mode indication.
- Allow controlled success/failure testing.
- Use the backend mock provider.
- Clearly identify test order confirmations.

### Order confirmation

Display:

- Internal order reference.
- Payment status.
- Final amount.
- Items and quantities.
- Delivery summary.
- A link to the order details page when appropriate.

### Checkout tab title

Correct the malformed title encoding:

`Checkout â€“ Pawgangs`

to:

`Checkout – Pawgangs`

## 12. Phase 10 — Order details integration

Inspect the existing:

`frontend-upstream/src/routes/orders.$orderId.tsx`

Ensure it displays real backend order data.

Verify:

- Authenticated order ownership.
- Secure guest-order access, if guest checkout is implemented.
- Correct payment and order status.
- Item snapshots.
- Delivery summary.
- Amount breakdown.
- Graceful pending, failed and cancelled states.

Do not expose another user's order.

## 13. Phase 11 — Backend and frontend tests

Add focused tests for:

### Backend

- Delivery input validation.
- Product/variant lookup.
- Server-authoritative pricing.
- Quantity validation.
- Free shipping calculation when configured.
- Inclusive tax handling.
- Order persistence.
- Duplicate order/idempotency behaviour.
- Razorpay order creation using a mocked HTTP client.
- Amount conversion to paise.
- Valid payment signature.
- Invalid payment signature.
- Mismatched provider order ID.
- Payment status and capture verification.
- Webhook signature validation against raw bytes.
- Duplicate webhook idempotency.
- Out-of-order webhook events.
- Guest order authorization, if supported.
- Mock payment success.
- Mock payment failure.
- Refusal to enable mock payment in production.
- Refusal to process live payments while checkout is disabled.

Never make live Razorpay API requests in automated tests.

### Frontend

- Delivery validation.
- Cart quantity changes.
- Item removal.
- Payment method selection.
- Order creation.
- Razorpay modal success/failure callbacks.
- Backend verification handling.
- Pending confirmation state.
- Cart clearing only after confirmed payment.
- Mock payment test flow.
- Error and loading states.

### Test execution

Inspect all test database fixtures and environment configuration before running database-writing tests.

Do not run migrations or destructive tests against:

- `furever_test`
- `furever_demo`

Do not run any test that could modify the existing databases unless its safety is established.

Run:

**Frontend:**

```powershell
npm test
npx tsc --noEmit
npm run build
npm audit
```

**Backend:**

```powershell
pytest
```

Run tests safely against mocked dependencies or a verified disposable database. If the existing test suite targets a protected database, do not execute the destructive portion. Explain exactly what was skipped.

Do not claim tests passed when they were not run.

## 14. Required environment variables

Inspect existing settings before adding variables. Avoid duplicate or inconsistent configuration.

Potential configuration includes:

```env
COMMERCE_CHECKOUT_ENABLED=false

PAYMENT_PROVIDER=razorpay

RAZORPAY_KEY_ID=
RAZORPAY_KEY_SECRET=
RAZORPAY_WEBHOOK_SECRET=

# Only when explicitly running local mock checkout:
PAYMENT_TEST_MODE=false
```

Retain existing shipping, tax and currency settings where they already exist.

Do not place Razorpay secrets in `VITE_*` variables.

Do not create or modify actual credentials. Produce an `.env.example` update only when appropriate; never overwrite real `.env` files.

Document which environment values are required for:

1. Disabled checkout.
2. Local mock checkout.
3. Razorpay Test Mode.
4. Production Razorpay mode.

Production must remain disabled until separately configured and explicitly approved.

## 15. Documentation

Update the relevant commerce and frontend integration documentation.

Document:

- Checkout API contract.
- Order state transitions.
- Payment state transitions.
- Razorpay callback verification.
- Webhook setup and event handling.
- Local mock payment setup.
- Required environment variables.
- Security safeguards.
- Database migration requirements.
- Deferred production activation steps.

Do not describe a mock payment as a real Razorpay payment.

## 16. Final acceptance criteria

The task is complete when:

1. The existing checkout design remains intact.
2. Backend computes all authoritative amounts.
3. Orders and items persist correctly.
4. Authenticated checkout works.
5. Guest checkout is secure if implemented.
6. Razorpay provider order creation works with mocked API tests.
7. Payment signature verification is correct.
8. Webhook signatures and duplicate events are handled safely.
9. Payment capture is verified before an order becomes paid.
10. The local mock provider works only in development mode.
11. The frontend is connected to the real backend contracts.
12. Order confirmation displays authoritative backend state.
13. Cart clearing happens only after confirmed payment.
14. Existing commerce and authentication tests remain passing.
15. TypeScript and production builds pass.
16. No production payment configuration is activated.

## 17. Final report

Return:

1. Existing commerce architecture discovered.
2. Existing tables/models reused.
3. Actual missing functionality.
4. Backend files changed.
5. Frontend files changed.
6. Migration file(s) created, if necessary.
7. Exact API endpoints introduced or completed.
8. Order lifecycle and payment lifecycle.
9. Razorpay signature and webhook implementation details.
10. Local mock-mode instructions.
11. All required environment variables.
12. Exact commands executed and test results.
13. Remaining integration or credential blockers.
14. Explicit confirmation that protected database, Supabase, deployment and production-payment safeguards were respected.

Do not call checkout production-ready just because a mock payment test passes.