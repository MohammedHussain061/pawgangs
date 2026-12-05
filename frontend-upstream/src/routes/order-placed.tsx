import { useCallback, useEffect, useRef, useState } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  FlaskConical,
  Loader2,
  Package,
  RefreshCw,
  ShieldCheck,
  Truck,
} from "lucide-react";

import { SiteLayout } from "@/components/site/SiteLayout";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  formatMinorCurrency,
  getOrder,
  type OrderResponse,
} from "@/lib/api";

type OrderStatusSearch = {
  orderId?: string | undefined;
};

export const Route = createFileRoute("/order-placed")({
  ssr: false,
  validateSearch: (search: Record<string, unknown>): OrderStatusSearch => ({
    orderId: typeof search["orderId"] === "string" ? search["orderId"] : undefined,
  }),
  head: () => ({
    meta: [
      { title: "Order status — Pawgangs" },
      { name: "robots", content: "noindex" },
    ],
  }),
  component: OrderPlacedRoute,
});

const POLL_INTERVAL_MS = 30_000;

const LIFECYCLE_STAGES = [
  { key: "pending", label: "Order placed", icon: ShieldCheck },
  { key: "confirmed", label: "Order confirmed", icon: CheckCircle2 },
  { key: "processing", label: "Processing", icon: Package },
  { key: "shipped", label: "Shipped", icon: Truck },
  { key: "delivered", label: "Delivered", icon: CheckCircle2 },
] as const;

function isTerminalOrder(order: OrderResponse | null): boolean {
  if (!order) return false;
  return (
    order.order_status === "delivered" ||
    order.order_status === "cancelled" ||
    order.payment_status === "failed" ||
    order.payment_status === "refunded"
  );
}

export function OrderPlacedView({
  orderId,
  pollIntervalMs = POLL_INTERVAL_MS,
}: {
  orderId?: string | undefined;
  pollIntervalMs?: number | undefined;
}) {
  const [order, setOrder] = useState<OrderResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(orderId));
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const requestSeqRef = useRef(0);

  const loadOrder = useCallback(
    async (silent = false) => {
      if (!orderId) {
        setLoading(false);
        setOrder(null);
        setErrorMsg("No order reference was provided.");
        return;
      }
      const seq = ++requestSeqRef.current;
      if (!silent) {
        setLoading(true);
        setErrorMsg(null);
      }
      try {
        const fetched = await getOrder(orderId);
        if (seq !== requestSeqRef.current) return;
        setOrder(fetched);
        setErrorMsg(null);
      } catch (err) {
        if (seq !== requestSeqRef.current) return;
        if (!silent) {
          setOrder(null);
          setErrorMsg(
            err instanceof ApiError
              ? err.message
              : "Unable to load order details. Please sign in or check your order reference.",
          );
        }
      } finally {
        if (seq === requestSeqRef.current && !silent) {
          setLoading(false);
        }
      }
    },
    [orderId],
  );

  useEffect(() => {
    void loadOrder(false);
  }, [loadOrder]);

  const terminal = isTerminalOrder(order);

  useEffect(() => {
    if (!orderId || terminal || pollIntervalMs <= 0) return;
    const timer = setInterval(() => {
      void loadOrder(true);
    }, pollIntervalMs);
    return () => clearInterval(timer);
  }, [orderId, terminal, pollIntervalMs, loadOrder]);

  if (loading) {
    return (
      <div className="container-site max-w-2xl py-24 text-center" data-testid="order-placed-loading">
        <Loader2 className="mx-auto size-10 animate-spin text-primary" />
        <p className="mt-4 text-sm text-muted-foreground">
          Verifying your order status with Pawgangs...
        </p>
      </div>
    );
  }

  if (!order) {
    return (
      <div className="container-site max-w-xl py-20 text-center" data-testid="order-placed-missing">
        <AlertCircle className="mx-auto size-12 text-muted-foreground" />
        <h1 className="display-lg mt-6">Order details unavailable</h1>
        <p className="mt-3 text-sm text-muted-foreground">
          {errorMsg ?? "We could not find an order matching this reference."}
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Button asChild size="lg">
            <Link to="/dashboard">View dashboard</Link>
          </Button>
          <Button asChild size="lg" variant="soft">
            <Link to="/collars">Continue shopping</Link>
          </Button>
        </div>
      </div>
    );
  }

  const isCaptured = order.payment_status === "captured";
  const isFailed = order.payment_status === "failed";
  const isCancelled =
    order.payment_status === "cancelled" || order.order_status === "cancelled";
  const isTestPayment = Boolean(order.payments?.some((p) => p.provider === "mock"));

  if (isFailed) {
    return (
      <div className="container-site max-w-xl py-20 text-center" data-testid="order-placed-failed-redirect">
        <AlertCircle className="mx-auto size-12 text-destructive" />
        <h1 className="display-lg mt-6">Payment was not completed</h1>
        <p className="mt-3 text-sm text-muted-foreground">
          Order <span className="font-semibold text-ink">{order.order_number}</span> has
          payment status <span className="font-medium capitalize">{order.payment_status}</span>.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Button asChild size="lg">
            <Link to="/order-failed" search={{ orderId: order.id }}>
              View failure & retry options
            </Link>
          </Button>
          <Button asChild size="lg" variant="soft">
            <Link to="/checkout">Return to cart</Link>
          </Button>
        </div>
      </div>
    );
  }

  if (isCancelled) {
    return (
      <div className="container-site max-w-xl py-20 text-center" data-testid="order-placed-cancelled-redirect">
        <AlertCircle className="mx-auto size-12 text-muted-foreground" />
        <h1 className="display-lg mt-6">Order cancelled</h1>
        <p className="mt-3 text-sm text-muted-foreground">
          Order <span className="font-semibold text-ink">{order.order_number}</span> was
          cancelled and has not been confirmed.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Button asChild size="lg">
            <Link to="/order-cancelled" search={{ orderId: order.id }}>
              View cancellation details
            </Link>
          </Button>
          <Button asChild size="lg" variant="soft">
            <Link to="/collars">Continue shopping</Link>
          </Button>
        </div>
      </div>
    );
  }

  if (!isCaptured) {
    return (
      <div className="container-site max-w-xl py-20 text-center" data-testid="order-placed-pending">
        <Clock className="mx-auto size-12 text-amber-600" />
        <h1 className="display-lg mt-6">Payment pending</h1>
        <p className="mt-3 text-sm text-muted-foreground">
          Order <span className="font-semibold text-ink">{order.order_number}</span> is awaiting
          verified payment confirmation (current status:{" "}
          <span className="font-medium capitalize">{order.payment_status}</span>).
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Button size="lg" onClick={() => void loadOrder()}>
            <RefreshCw className="size-4" /> Refresh status
          </Button>
          <Button asChild size="lg" variant="soft">
            <Link to="/collars">Continue shopping</Link>
          </Button>
        </div>
      </div>
    );
  }

  const addr = order.shipping_address_snapshot ?? {};
  const addressParts = [
    addr["address_line1"],
    addr["address_line2"],
    addr["city"],
    addr["state"],
    addr["postal_code"],
    addr["country"],
  ]
    .filter((v) => typeof v === "string" && v.trim().length > 0)
    .join(", ");

  return (
    <div className="container-site max-w-2xl py-20 text-center" data-testid="order-placed-confirmed">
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
        <div className="mt-4 border-t border-border pt-3 flex justify-between text-sm font-bold text-ink">
          <span>Total paid</span>
          <span>{formatMinorCurrency(order.total_minor_units, order.currency)}</span>
        </div>
        {addressParts && (
          <p className="mt-4 text-xs text-muted-foreground">
            Delivering to{" "}
            {typeof addr["full_name"] === "string" ? `${addr["full_name"]}, ` : ""}
            {addressParts}
          </p>
        )}
      </div>
      <div className="mt-8 rounded-3xl border border-border bg-card p-6 text-left" data-testid="order-tracking-section">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="font-bold text-ink">What happens next?</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">
              Order status:{" "}
              <span className="font-semibold capitalize text-ink">{order.order_status}</span>
              {" · "}Payment status:{" "}
              <span className="font-semibold capitalize text-ink">{order.payment_status}</span>
            </p>
          </div>
          <Button asChild size="sm">
            <Link to="/orders/$orderId" params={{ orderId: order.id }}>
              Track order
            </Link>
          </Button>
        </div>

        <ol className="mt-5 space-y-3" aria-label="Order tracking timeline">
          {LIFECYCLE_STAGES.map((stage, idx) => {
            const currentIdx = Math.max(
              0,
              LIFECYCLE_STAGES.findIndex((s) => s.key === order.order_status),
            );
            const isCompleted = idx < currentIdx || (idx === currentIdx && order.order_status === "delivered");
            const isCurrent = idx === currentIdx && order.order_status !== "delivered";
            const Icon = stage.icon;

            return (
              <li
                key={stage.key}
                data-stage={stage.key}
                data-state={isCompleted ? "completed" : isCurrent ? "current" : "upcoming"}
                className="flex items-center gap-3"
              >
                <span
                  className={`grid size-7 shrink-0 place-items-center rounded-full border text-xs ${
                    isCompleted
                      ? "border-success bg-success text-white"
                      : isCurrent
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-muted text-muted-foreground"
                  }`}
                >
                  <Icon className="size-3.5" aria-hidden="true" />
                </span>
                <div className="min-w-0 flex-1">
                  <p
                    className={`text-sm font-medium ${
                      isCompleted || isCurrent ? "text-ink" : "text-muted-foreground"
                    }`}
                  >
                    {stage.label}
                  </p>
                  {stage.key === "pending" && (
                    <p className="text-xs text-muted-foreground">
                      {new Date(order.created_at).toLocaleString()}
                    </p>
                  )}
                  {stage.key === "delivered" &&
                    order.order_status === "delivered" &&
                    order.updated_at !== order.created_at && (
                      <p className="text-xs text-muted-foreground">
                        {new Date(order.updated_at).toLocaleString()}
                      </p>
                    )}
                </div>
              </li>
            );
          })}
        </ol>
      </div>

      <div className="mt-8 flex flex-wrap justify-center gap-3">
        <Button asChild size="lg">
          <Link to="/orders/$orderId" params={{ orderId: order.id }}>
            View order details
          </Link>
        </Button>
        <Button asChild size="lg" variant="soft">
          <Link to="/collars">Continue shopping</Link>
        </Button>
      </div>
    </div>
  );
}

function OrderPlacedRoute() {
  const { orderId } = Route.useSearch();
  return (
    <SiteLayout>
      <OrderPlacedView orderId={orderId} />
    </SiteLayout>
  );
}
