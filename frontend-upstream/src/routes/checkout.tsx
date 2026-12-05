import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  CreditCard,
  FlaskConical,
  Landmark,
  Loader2,
  Lock,
  Minus,
  Plus,
  ShoppingBag,
  Smartphone,
  Trash2,
  Wallet,
} from "lucide-react";
import { SiteLayout } from "@/components/site/SiteLayout";
import { SearchableSelect } from "@/components/commerce/SearchableSelect";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cartActions, useCart } from "@/hooks/use-cart";
import {
  countryHasSubdivisions,
  countryRequiresPostalCode,
  getAllCountries,
  getCitiesForCountryAndState,
  getCountryByIso,
  getPostalLabel,
  getPostalPlaceholder,
  getRegionLabel,
  getStatesForCountry,
  isValidCityForSelection,
  isValidStateForCountry,
  validateCheckoutForm,
  type CheckoutFieldId,
  type InternationalAddressForm,
} from "@/lib/address-validation";
import {
  ApiError,
  createOrder,
  formatMinorCurrency,
  getCommerceConfig,
  getCurrentUser,
  getOrder,
  initiateOrderPayment,
  verifyOrderPayment,
  type CommerceConfigResponse,
  type OrderResponse,
} from "@/lib/api";
import { cartTotals, lineKey } from "@/lib/cart";
import { formatINR, getCollar, tileClass } from "@/lib/catalog";
import { cn } from "@/lib/utils";

declare global {
  interface Window {
    Razorpay?: new (options: {
      key: string;
      amount: number;
      currency: string;
      name: string;
      description?: string;
      order_id: string;
      prefill?: {
        name?: string;
        email?: string;
        contact?: string;
        method?: string;
      };
      handler: (response: {
        razorpay_order_id: string;
        razorpay_payment_id: string;
        razorpay_signature: string;
      }) => void;
      modal?: {
        ondismiss?: () => void;
      };
    }) => {
      open: () => void;
      on: (event: string, cb: (resp: { error?: { description?: string } }) => void) => void;
    };
  }
}

export const Route = createFileRoute("/checkout")({
  ssr: false,
  head: () => ({
    meta: [
      { title: "Checkout – Pawgangs" },
      {
        name: "description",
        content:
          "Review your Pawgangs collars, add delivery details and pay securely with Razorpay.",
      },
      { name: "robots", content: "noindex" },
    ],
  }),
  component: CheckoutPage,
});

const METHODS = [
  { id: "upi", label: "UPI", hint: "GPay, PhonePe, Paytm", icon: Smartphone },
  { id: "card", label: "Card", hint: "Visa, Mastercard, RuPay", icon: CreditCard },
  { id: "netbanking", label: "Netbanking", hint: "All major banks", icon: Landmark },
  { id: "wallet", label: "Wallet", hint: "Paytm, Mobikwik", icon: Wallet },
] as const;

type PaymentMethodId = (typeof METHODS)[number]["id"];

const FIELD_ORDER: CheckoutFieldId[] = [
  "name",
  "phone",
  "email",
  "country",
  "state",
  "city",
  "address",
  "addressLine2",
  "pincode",
];

function loadRazorpayScript(): Promise<boolean> {
  if (typeof window === "undefined") return Promise.resolve(false);
  if (window.Razorpay) return Promise.resolve(true);
  return new Promise((resolve) => {
    const existing = document.getElementById("razorpay-checkout-js");
    if (existing) {
      existing.addEventListener("load", () => resolve(Boolean(window.Razorpay)), { once: true });
      existing.addEventListener("error", () => resolve(false), { once: true });
      return;
    }
    const script = document.createElement("script");
    script.id = "razorpay-checkout-js";
    script.src = "https://checkout.razorpay.com/v1/checkout.js";
    script.async = true;
    script.onload = () => resolve(Boolean(window.Razorpay));
    script.onerror = () => resolve(false);
    document.body.appendChild(script);
  });
}

function CheckoutPage() {
  const navigate = useNavigate();
  const lines = useCart();
  const totals = cartTotals(lines);
  const [method, setMethod] = useState<PaymentMethodId>("upi");
  const [delivery, setDelivery] = useState<InternationalAddressForm>({
    name: "",
    phone: "",
    email: "",
    country: "IN",
    state: "",
    city: "",
    address: "",
    addressLine2: "",
    pincode: "",
  });
  const [fieldErrors, setFieldErrors] = useState<Partial<Record<CheckoutFieldId, string>>>({});
  const [config, setConfig] = useState<CommerceConfigResponse | null>(null);
  const [isAuthenticated, setIsAuthenticated] = useState<boolean | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [confirmedOrder, setConfirmedOrder] = useState<{
    order: OrderResponse;
    isTestPayment: boolean;
  } | null>(null);
  const [pendingOrder, setPendingOrder] = useState<OrderResponse | null>(null);
  const [mockOutcome, setMockOutcome] = useState<"success" | "failed" | "cancelled">("success");
  const inFlightRef = useRef(false);
  const idempotencyKeyRef = useRef<string | null>(null);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [cfg, user] = await Promise.all([
          getCommerceConfig().catch(() => null),
          getCurrentUser().catch(() => null),
        ]);
        if (!active) return;
        setConfig(cfg);
        setIsAuthenticated(Boolean(user));
        if (user?.email) {
          setDelivery((prev) => (prev.email ? prev : { ...prev, email: user.email }));
        }
      } catch {
        if (active) setIsAuthenticated(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const countryOptions = useMemo(
    () =>
      getAllCountries().map((c) => ({
        value: c.isoCode,
        label: c.name,
        keywords: c.isoCode,
        hint: c.phonecode,
      })),
    [],
  );

  const stateOptions = useMemo(
    () =>
      getStatesForCountry(delivery.country).map((s) => ({
        value: s.name,
        label: s.name,
        keywords: s.isoCode,
      })),
    [delivery.country],
  );

  const cityOptions = useMemo(
    () =>
      getCitiesForCountryAndState(delivery.country, delivery.state).map(
        (cityName) => ({
          value: cityName,
          label: cityName,
        }),
      ),
    [delivery.country, delivery.state],
  );

  const [manualCityMode, setManualCityMode] = useState(false);

  const hasSubdivisions = countryHasSubdivisions(delivery.country);
  const hasCities = cityOptions.length > 0;
  const requiresPostal = countryRequiresPostalCode(delivery.country);
  const selectedCountry = getCountryByIso(delivery.country);

  const updateField = (id: CheckoutFieldId, value: string) => {
    setDelivery((prev) => ({ ...prev, [id]: value }));
    if (fieldErrors[id]) {
      setFieldErrors((prev) => {
        const next = { ...prev };
        delete next[id];
        return next;
      });
    }
  };

  const handleCountryChange = (nextCountry: string) => {
    setManualCityMode(false);
    setDelivery((prev) => {
      const keepState =
        prev.state && isValidStateForCountry(nextCountry, prev.state)
          ? prev.state
          : "";
      const keepCity =
        prev.city && isValidCityForSelection(nextCountry, keepState, prev.city)
          ? prev.city
          : "";
      return {
        ...prev,
        country: nextCountry,
        state: keepState,
        city: keepCity,
      };
    });
    setFieldErrors((prev) => {
      const next = { ...prev };
      delete next.country;
      delete next.state;
      delete next.city;
      delete next.pincode;
      delete next.phone;
      return next;
    });
  };

  const handleStateChange = (nextState: string) => {
    setManualCityMode(false);
    setDelivery((prev) => {
      const keepCity =
        prev.city && isValidCityForSelection(prev.country, nextState, prev.city)
          ? prev.city
          : "";
      return {
        ...prev,
        state: nextState,
        city: keepCity,
      };
    });
    setFieldErrors((prev) => {
      const next = { ...prev };
      delete next.state;
      delete next.city;
      return next;
    });
  };

  async function handleCheckoutSubmit(
    e: FormEvent,
    overrideMockOutcome?: "success" | "failed" | "cancelled",
  ) {
    e.preventDefault();
    if (inFlightRef.current) return;

    const { errors: validationErrors, normalizedPhone } = validateCheckoutForm(delivery);
    if (Object.keys(validationErrors).length > 0 || !normalizedPhone) {
      setFieldErrors(validationErrors);
      setErrorMsg("Please correct the highlighted delivery fields.");
      const firstInvalid = FIELD_ORDER.find((f) => Boolean(validationErrors[f]));
      if (firstInvalid && typeof document !== "undefined") {
        document.getElementById(firstInvalid)?.focus();
      }
      return;
    }

    if (!config || !config.checkout_enabled || config.payment_mode === "disabled") {
      setErrorMsg(
        "Online checkout is currently disabled on the server. Enable COMMERCE_CHECKOUT_ENABLED and a payment provider to place orders.",
      );
      return;
    }

    inFlightRef.current = true;
    setIsSubmitting(true);
    setErrorMsg(null);
    setPendingOrder(null);

    try {
      const orderIdemKey = idempotencyKeyRef.current ?? `ord-${crypto.randomUUID()}`;
      idempotencyKeyRef.current = orderIdemKey;

      const order = await createOrder({
        idempotency_key: orderIdemKey,
        payment_preference: method,
        shipping_address: {
          full_name: delivery.name.trim(),
          phone: normalizedPhone,
          email: delivery.email.trim().toLowerCase(),
          address_line1: delivery.address.trim(),
          address_line2: delivery.addressLine2?.trim() || null,
          city: delivery.city.trim(),
          state: delivery.state.trim(),
          postal_code: delivery.pincode.trim(),
          country: delivery.country.trim().toUpperCase(),
        },
        items: lines.map((l) => ({
          slug: l.slug,
          size: l.size,
          quantity: l.qty,
        })),
      });

      const paymentInit = await initiateOrderPayment(order.id, `pay-${crypto.randomUUID()}`);
      const payload = paymentInit.provider_checkout_payload;

      if (payload.provider === "mock") {
        const chosenOutcome = overrideMockOutcome ?? mockOutcome;
        const verifyRes = await verifyOrderPayment(order.id, {
          provider_order_id: payload.provider_order_id,
          provider_payment_id: `mock_pay_${chosenOutcome}_${Date.now()}`,
          mock_outcome: chosenOutcome,
        });
        if (verifyRes.verified) {
          cartActions.clear();
          idempotencyKeyRef.current = null;
          setConfirmedOrder({ order: verifyRes.order, isTestPayment: true });
          await navigate({
            to: "/order-placed",
            search: { orderId: verifyRes.order.id },
          });
        } else if (chosenOutcome === "cancelled") {
          await navigate({
            to: "/order-cancelled",
            search: { orderId: verifyRes.order.id },
          });
        } else {
          await navigate({
            to: "/order-failed",
            search: { orderId: verifyRes.order.id },
          });
        }
        return;
      }

      if (payload.provider === "razorpay") {
        const loaded = await loadRazorpayScript();
        if (!loaded || !window.Razorpay || !payload.key_id) {
          setErrorMsg("Unable to load Razorpay Checkout. Please check your connection and retry.");
          return;
        }

        await new Promise<void>((resolve) => {
          const rzp = new window.Razorpay!({
            key: payload.key_id!,
            amount: payload.amount_minor_units,
            currency: payload.currency,
            name: "Pawgangs",
            description: `Order ${order.order_number}`,
            order_id: payload.provider_order_id,
            prefill: {
              name: delivery.name.trim(),
              email: delivery.email.trim(),
              contact: delivery.phone.trim(),
              method,
            },
            handler: async (response) => {
              try {
                const verifyRes = await verifyOrderPayment(order.id, {
                  provider_order_id: response.razorpay_order_id,
                  provider_payment_id: response.razorpay_payment_id,
                  signature: response.razorpay_signature,
                });
                if (verifyRes.verified) {
                  cartActions.clear();
                  idempotencyKeyRef.current = null;
                  setConfirmedOrder({ order: verifyRes.order, isTestPayment: false });
                  await navigate({
                    to: "/order-placed",
                    search: { orderId: verifyRes.order.id },
                  });
                } else if (verifyRes.order.payment_status === "authorized") {
                  setPendingOrder(verifyRes.order);
                } else {
                  await navigate({
                    to: "/order-failed",
                    search: { orderId: verifyRes.order.id },
                  });
                }
              } catch (err) {
                setErrorMsg(
                  err instanceof ApiError
                    ? err.message
                    : "Could not verify payment signature with server.",
                );
              } finally {
                resolve();
              }
            },
            modal: {
              ondismiss: () => {
                setErrorMsg("Payment window closed before completion. Your cart is unchanged.");
                resolve();
              },
            },
          });

          rzp.on("payment.failed", (resp) => {
            setErrorMsg(resp.error?.description || "Payment failed. Please try again.");
            void navigate({
              to: "/order-failed",
              search: { orderId: order.id },
            });
            resolve();
          });

          rzp.open();
        });
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setErrorMsg(err.message || "Checkout request failed.");
      } else {
        setErrorMsg("An unexpected error occurred during checkout.");
      }
    } finally {
      setIsSubmitting(false);
      inFlightRef.current = false;
    }
  }

  async function refreshPendingOrder() {
    if (!pendingOrder) return;
    try {
      const updated = await getOrder(pendingOrder.id);
      if (updated.payment_status === "captured") {
        cartActions.clear();
        idempotencyKeyRef.current = null;
        setPendingOrder(null);
        setConfirmedOrder({
          order: updated,
          isTestPayment: config?.payment_mode === "mock",
        });
      } else {
        setPendingOrder(updated);
      }
    } catch (err) {
      if (err instanceof ApiError) setErrorMsg(err.message);
    }
  }

  if (confirmedOrder) {
    const { order, isTestPayment } = confirmedOrder;
    return (
      <SiteLayout>
        <div className="container-site max-w-2xl py-20 text-center">
          <CheckCircle2 className="mx-auto size-14 text-success" />
          <h1 className="display-lg mt-6">
            {isTestPayment ? "Test order confirmed" : "Order confirmed"}
          </h1>
          <p className="mt-4 text-muted-foreground">
            Order <span className="font-semibold text-ink">{order.order_number}</span> ·{" "}
            {formatMinorCurrency(order.total_minor_units, order.currency)} ·{" "}
            <span className="capitalize">{order.payment_status}</span>
          </p>
          {isTestPayment && (
            <p className="mt-2 inline-flex items-center gap-1.5 rounded-full bg-amber-500/10 px-3 py-1 text-xs font-medium text-amber-800">
              <FlaskConical className="size-3.5" /> Simulated local mock payment — no real money was
              charged
            </p>
          )}
          <div className="mt-8 rounded-3xl border border-border bg-card p-6 text-left">
            <h2 className="font-bold text-ink">Items</h2>
            <ul className="mt-3 divide-y divide-border text-sm">
              {order.items.map((item) => (
                <li key={item.id} className="flex justify-between py-2">
                  <span>
                    {item.product_name_snapshot} (Size {item.selected_size}) × {item.quantity}
                  </span>
                  <span className="font-semibold text-ink">
                    {formatMinorCurrency(item.total_minor_units, order.currency)}
                  </span>
                </li>
              ))}
            </ul>
            <p className="mt-4 text-xs text-muted-foreground">
              Delivering to{" "}
              {String(order.shipping_address_snapshot["full_name"] ?? "")},{" "}
              {String(order.shipping_address_snapshot["address_line1"] ?? "")},{" "}
              {String(order.shipping_address_snapshot["city"] ?? "")}{" "}
              {String(order.shipping_address_snapshot["postal_code"] ?? "")}
            </p>
          </div>
          <div className="mt-8 flex flex-wrap justify-center gap-3">
            <Button asChild size="lg">
              <Link to="/orders/$orderId" params={{ orderId: order.id }}>
                View order details
              </Link>
            </Button>
            <Button asChild size="lg" variant="soft">
              <Link to="/collars">Back to collars</Link>
            </Button>
          </div>
        </div>
      </SiteLayout>
    );
  }

  if (pendingOrder) {
    return (
      <SiteLayout>
        <div className="container-site max-w-xl py-24 text-center">
          <Loader2 className="mx-auto size-12 animate-spin text-primary" />
          <h1 className="display-lg mt-6">Confirming payment</h1>
          <p className="mt-4 text-muted-foreground">
            Order <span className="font-semibold text-ink">{pendingOrder.order_number}</span> is
            awaiting final capture confirmation ({pendingOrder.payment_status}).
          </p>
          <Button size="lg" className="mt-8" onClick={refreshPendingOrder}>
            Refresh order status
          </Button>
        </div>
      </SiteLayout>
    );
  }

  if (lines.length === 0) {
    return (
      <SiteLayout>
        <div className="container-site max-w-xl py-24 text-center">
          <ShoppingBag className="mx-auto size-12 text-muted-foreground" />
          <h1 className="display-lg mt-6">Your cart is empty</h1>
          <p className="mt-4 text-muted-foreground">Pick a collar and size to get started.</p>
          <Button asChild size="lg" className="mt-8">
            <Link to="/collars">Shop collars</Link>
          </Button>
        </div>
      </SiteLayout>
    );
  }

  const isMockMode = config?.payment_mode === "mock";
  const isDisabledMode = !config || !config.checkout_enabled || config.payment_mode === "disabled";

  return (
    <SiteLayout>
      <div className="container-site pt-6">
        <Link
          to="/collars"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-ink"
        >
          <ArrowLeft className="size-4" /> Continue shopping
        </Link>
        <h1 className="mt-4 text-4xl font-extrabold tracking-tight sm:text-5xl">Checkout</h1>
      </div>

      <form
        onSubmit={(e) => void handleCheckoutSubmit(e)}
        className="container-site grid gap-10 py-10 lg:grid-cols-[1.15fr_0.85fr] lg:gap-14"
        noValidate
      >
        <div className="space-y-10">
          {isAuthenticated === false && (
            <div className="rounded-2xl border border-border bg-card p-4 text-sm text-muted-foreground">
              Checking out as a guest — or{" "}
              <Link to="/sign-in" className="font-semibold text-primary underline">
                sign in
              </Link>{" "}
              to save this order to your Pawgangs account.
            </div>
          )}

          {isMockMode && (
            <div className="flex items-start gap-3 rounded-2xl border border-amber-500/40 bg-amber-500/10 p-4 text-sm text-amber-900">
              <FlaskConical className="mt-0.5 size-4 shrink-0" />
              <div>
                <p className="font-semibold">Local Test Payment Mode (Mock)</p>
                <p className="mt-0.5 text-xs">
                  Orders are persisted to PostgreSQL with authoritative backend pricing, and payments
                  are simulated locally without Razorpay credentials.
                </p>
              </div>
            </div>
          )}

          {isDisabledMode && config !== null && (
            <div className="flex items-start gap-3 rounded-2xl border border-border bg-muted/60 p-4 text-sm text-muted-foreground">
              <AlertCircle className="mt-0.5 size-4 shrink-0" />
              <span>
                Online checkout is currently disabled (`COMMERCE_CHECKOUT_ENABLED=false`).
              </span>
            </div>
          )}

          {isAuthenticated === false && (
            <div className="flex items-center justify-between gap-3 rounded-2xl border border-primary/30 bg-primary/5 p-4 text-sm">
              <span>Sign in to your Pawgangs account to place and track your order.</span>
              <Button asChild size="sm">
                <Link to="/sign-in">Sign in</Link>
              </Button>
            </div>
          )}

          {errorMsg && (
            <div
              role="alert"
              className="flex items-start gap-2 rounded-2xl border border-danger/30 bg-danger-soft p-4 text-sm text-danger"
            >
              <AlertCircle className="mt-0.5 size-4 shrink-0" />
              <span>{errorMsg}</span>
            </div>
          )}

          <section>
            <h2 className="text-xl font-bold">1. Delivery details</h2>
            <div className="mt-5 grid gap-4 rounded-3xl border border-border bg-card p-6 sm:grid-cols-2">
              <div className="grid gap-2 sm:col-span-2">
                <Label htmlFor="name">
                  Full name <span className="text-danger">*</span>
                </Label>
                <Input
                  id="name"
                  name="name"
                  required
                  value={delivery.name}
                  onChange={(e) => updateField("name", e.target.value)}
                  autoComplete="name"
                  placeholder="e.g. Ananya Rao"
                  aria-invalid={Boolean(fieldErrors.name)}
                  className="h-11"
                />
                {fieldErrors.name && (
                  <p className="text-xs text-danger">{fieldErrors.name}</p>
                )}
              </div>

              <div className="grid gap-2">
                <Label htmlFor="phone">
                  Phone number <span className="text-danger">*</span>
                </Label>
                <Input
                  id="phone"
                  name="phone"
                  type="tel"
                  required
                  value={delivery.phone}
                  onChange={(e) => updateField("phone", e.target.value)}
                  autoComplete="tel"
                  placeholder={
                    selectedCountry
                      ? `${selectedCountry.phonecode} phone number`
                      : "+91 98765 43210"
                  }
                  aria-invalid={Boolean(fieldErrors.phone)}
                  className="h-11"
                />
                {fieldErrors.phone && (
                  <p className="text-xs text-danger">{fieldErrors.phone}</p>
                )}
              </div>

              <div className="grid gap-2">
                <Label htmlFor="email">
                  Email <span className="text-danger">*</span>
                </Label>
                <Input
                  id="email"
                  name="email"
                  type="email"
                  required
                  value={delivery.email}
                  onChange={(e) => updateField("email", e.target.value)}
                  autoComplete="email"
                  placeholder="you@example.com"
                  aria-invalid={Boolean(fieldErrors.email)}
                  className="h-11"
                />
                {fieldErrors.email && (
                  <p className="text-xs text-danger">{fieldErrors.email}</p>
                )}
              </div>

              <div className="grid gap-2">
                <Label htmlFor="country">
                  Country <span className="text-danger">*</span>
                </Label>
                <SearchableSelect
                  id="country"
                  value={delivery.country}
                  onValueChange={handleCountryChange}
                  options={countryOptions}
                  placeholder="Select country"
                  searchPlaceholder="Search country or code..."
                  emptyText="No matching country."
                  ariaInvalid={Boolean(fieldErrors.country)}
                />
                {fieldErrors.country && (
                  <p className="text-xs text-danger">{fieldErrors.country}</p>
                )}
              </div>

              <div className="grid gap-2">
                <Label htmlFor="state">
                  {getRegionLabel(delivery.country)}{" "}
                  {hasSubdivisions ? (
                    <span className="text-danger">*</span>
                  ) : (
                    <span className="text-xs font-normal text-muted-foreground">
                      (optional)
                    </span>
                  )}
                </Label>
                {hasSubdivisions ? (
                  <SearchableSelect
                    id="state"
                    value={delivery.state}
                    onValueChange={handleStateChange}
                    options={stateOptions}
                    placeholder={`Select ${getRegionLabel(delivery.country).toLowerCase()}`}
                    searchPlaceholder={`Search ${getRegionLabel(delivery.country).toLowerCase()}...`}
                    emptyText="No matching region."
                    ariaInvalid={Boolean(fieldErrors.state)}
                  />
                ) : (
                  <Input
                    id="state"
                    name="state"
                    value={delivery.state}
                    onChange={(e) => handleStateChange(e.target.value)}
                    autoComplete="address-level1"
                    placeholder="Region / Province (if applicable)"
                    aria-invalid={Boolean(fieldErrors.state)}
                    className="h-11"
                  />
                )}
                {fieldErrors.state && (
                  <p className="text-xs text-danger">{fieldErrors.state}</p>
                )}
              </div>

              <div className="grid gap-2">
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor="city">
                    City <span className="text-danger">*</span>
                  </Label>
                  {hasCities && manualCityMode && (
                    <button
                      type="button"
                      onClick={() => setManualCityMode(false)}
                      className="text-xs font-medium text-primary hover:underline"
                    >
                      Choose from list
                    </button>
                  )}
                </div>
                {hasCities && !manualCityMode ? (
                  <SearchableSelect
                    id="city"
                    value={delivery.city}
                    onValueChange={(val) => updateField("city", val)}
                    options={cityOptions}
                    placeholder="Select city"
                    searchPlaceholder="Search city..."
                    emptyText="No matching city."
                    ariaInvalid={Boolean(fieldErrors.city)}
                    footerAction={
                      <button
                        type="button"
                        onClick={() => {
                          setManualCityMode(true);
                          updateField("city", "");
                        }}
                        className="w-full rounded-lg px-2 py-1.5 text-left text-xs font-medium text-primary hover:bg-muted"
                      >
                        Can’t find your city? Enter manually
                      </button>
                    }
                  />
                ) : (
                  <Input
                    id="city"
                    name="city"
                    required
                    value={delivery.city}
                    onChange={(e) => updateField("city", e.target.value)}
                    autoComplete="address-level2"
                    placeholder={
                      hasSubdivisions && !delivery.state
                        ? `Select ${getRegionLabel(delivery.country).toLowerCase()} first or enter city`
                        : "City / Town"
                    }
                    aria-invalid={Boolean(fieldErrors.city)}
                    className="h-11"
                  />
                )}
                {fieldErrors.city && (
                  <p className="text-xs text-danger">{fieldErrors.city}</p>
                )}
              </div>

              <div className="grid gap-2">
                <Label htmlFor="pincode">
                  {getPostalLabel(delivery.country)}{" "}
                  {requiresPostal && <span className="text-danger">*</span>}
                </Label>
                <Input
                  id="pincode"
                  name="pincode"
                  required={requiresPostal}
                  value={delivery.pincode}
                  onChange={(e) => updateField("pincode", e.target.value)}
                  autoComplete="postal-code"
                  placeholder={getPostalPlaceholder(delivery.country)}
                  aria-invalid={Boolean(fieldErrors.pincode)}
                  className="h-11"
                />
                {fieldErrors.pincode && (
                  <p className="text-xs text-danger">{fieldErrors.pincode}</p>
                )}
              </div>

              <div className="grid gap-2 sm:col-span-2">
                <Label htmlFor="address">
                  Street address <span className="text-danger">*</span>
                </Label>
                <Input
                  id="address"
                  name="address"
                  required
                  value={delivery.address}
                  onChange={(e) => updateField("address", e.target.value)}
                  autoComplete="address-line1"
                  placeholder="House number, street name, neighbourhood"
                  aria-invalid={Boolean(fieldErrors.address)}
                  className="h-11"
                />
                {fieldErrors.address && (
                  <p className="text-xs text-danger">{fieldErrors.address}</p>
                )}
              </div>

              <div className="grid gap-2 sm:col-span-2">
                <Label htmlFor="addressLine2">
                  Apartment, suite, floor{" "}
                  <span className="text-xs font-normal text-muted-foreground">
                    (optional)
                  </span>
                </Label>
                <Input
                  id="addressLine2"
                  name="addressLine2"
                  value={delivery.addressLine2 ?? ""}
                  onChange={(e) => updateField("addressLine2", e.target.value)}
                  autoComplete="address-line2"
                  placeholder="Apt, suite, unit, landmark"
                  className="h-11"
                />
              </div>
            </div>
          </section>

          <section>
            <h2 className="text-xl font-bold">2. Payment</h2>
            <div className="mt-5 rounded-3xl border border-border bg-card p-6">
              <div className="flex items-center justify-between gap-3">
                <p className="text-sm text-muted-foreground">
                  {isMockMode ? (
                    <>
                      Test mode via <span className="font-bold text-ink">Local Mock Gateway</span>
                    </>
                  ) : (
                    <>
                      Secured by <span className="font-bold text-ink">Razorpay</span>
                    </>
                  )}
                </p>
                <Lock className="size-4 shrink-0 text-muted-foreground" />
              </div>
              <div
                role="radiogroup"
                aria-label="Payment method"
                className="mt-4 grid gap-3 sm:grid-cols-2"
              >
                {METHODS.map(({ id, label, hint, icon: Icon }) => (
                  <button
                    key={id}
                    type="button"
                    role="radio"
                    aria-checked={method === id}
                    onClick={() => setMethod(id)}
                    className={cn(
                      "flex items-center gap-3 rounded-2xl border p-4 text-left transition-all",
                      method === id
                        ? "border-primary bg-primary/5 ring-2 ring-primary"
                        : "border-border hover:border-primary/40",
                    )}
                  >
                    <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-muted text-ink">
                      <Icon className="size-5" />
                    </span>
                    <span className="min-w-0">
                      <span className="block font-semibold text-ink">{label}</span>
                      <span className="block truncate text-xs text-muted-foreground">{hint}</span>
                    </span>
                  </button>
                ))}
              </div>
              <p className="mt-4 text-xs text-muted-foreground">
                {isMockMode
                  ? "Select a simulated test outcome below to verify order persistence and payment reconciliation."
                  : "You'll complete payment in the secure Razorpay window."}
              </p>

              {isMockMode && (
                <div className="mt-4 flex flex-wrap gap-2">
                  {(["success", "failed", "cancelled"] as const).map((outcome) => (
                    <button
                      key={outcome}
                      type="button"
                      onClick={() => setMockOutcome(outcome)}
                      className={cn(
                        "rounded-lg border px-3 py-1.5 text-xs font-medium capitalize",
                        mockOutcome === outcome
                          ? "border-primary bg-primary/10 text-primary"
                          : "border-border text-muted-foreground hover:text-ink",
                      )}
                    >
                      Simulate {outcome}
                    </button>
                  ))}
                </div>
              )}
            </div>
          </section>
        </div>

        <aside className="lg:sticky lg:top-24 lg:self-start">
          <div className="rounded-3xl border border-border bg-card p-6">
            <h2 className="text-xl font-bold">Your order</h2>
            <ul className="mt-5 divide-y divide-border">
              {lines.map((l) => {
                const c = getCollar(l.slug);
                if (!c) return null;
                const key = lineKey(l);
                return (
                  <li key={key} className="flex gap-4 py-4">
                    <img
                      src={c.image}
                      alt=""
                      className={cn("size-20 shrink-0 rounded-2xl object-cover", tileClass[c.tile])}
                    />
                    <div className="min-w-0 flex-1">
                      <div className="flex justify-between gap-2">
                        <p className="truncate font-semibold text-ink">{c.name}</p>
                        <p className="shrink-0 font-display font-bold text-ink">
                          {formatINR(c.price * l.qty)}
                        </p>
                      </div>
                      <p className="text-sm text-muted-foreground">Size {l.size}</p>
                      <div className="mt-2 flex items-center gap-2">
                        <div className="flex items-center rounded-lg border border-border">
                          <button
                            type="button"
                            className="grid size-8 place-items-center"
                            aria-label={`Decrease ${c.name}`}
                            onClick={() => cartActions.setQty(key, l.qty - 1)}
                          >
                            <Minus className="size-3.5" />
                          </button>
                          <span className="w-6 text-center text-sm font-bold">{l.qty}</span>
                          <button
                            type="button"
                            className="grid size-8 place-items-center"
                            aria-label={`Increase ${c.name}`}
                            onClick={() => cartActions.setQty(key, l.qty + 1)}
                          >
                            <Plus className="size-3.5" />
                          </button>
                        </div>
                        <button
                          type="button"
                          className="grid size-8 place-items-center text-muted-foreground hover:text-ink"
                          aria-label={`Remove ${c.name}`}
                          onClick={() => cartActions.setQty(key, 0)}
                        >
                          <Trash2 className="size-4" />
                        </button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
            <dl className="mt-2 space-y-2 border-t border-border pt-4 text-sm">
              <div className="flex justify-between">
                <dt className="text-muted-foreground">Subtotal</dt>
                <dd>{formatINR(totals.subtotal)}</dd>
              </div>
              <div className="flex justify-between">
                <dt className="text-muted-foreground">Delivery</dt>
                <dd className="text-success">
                  {config?.shipping_minor_units && config.shipping_minor_units > 0
                    ? formatMinorCurrency(config.shipping_minor_units, config.currency)
                    : "Free"}
                </dd>
              </div>
              <div className="flex justify-between pt-2 text-lg font-bold text-ink">
                <dt>Total</dt>
                <dd className="font-display">{formatINR(totals.total)}</dd>
              </div>
            </dl>
            <p className="mt-1 text-xs text-muted-foreground">
              {config?.tax_inclusive === false && config.tax_basis_points
                ? `Plus ${config.tax_basis_points / 100}% tax calculated at order creation`
                : "Inclusive of taxes"}
            </p>
            <Button
              type="submit"
              size="lg"
              className="mt-6 h-12 w-full"
              disabled={isSubmitting || isDisabledMode}
            >
              {isSubmitting ? (
                <>
                  <Loader2 className="size-4 animate-spin" /> Processing...
                </>
              ) : (
                <>
                  <Lock /> {isMockMode ? `Pay (Test) ${formatINR(totals.total)}` : `Pay ${formatINR(totals.total)}`}
                </>
              )}
            </Button>
          </div>
        </aside>
      </form>
    </SiteLayout>
  );
}
