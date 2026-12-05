import { useCallback, useEffect, useState } from "react";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Loader2,
  RefreshCw,
} from "lucide-react";

import { SiteLayout } from "@/components/site/SiteLayout";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  formatMinorCurrency,
  getOrder,
  initiateOrderPayment,
  verifyOrderPayment,
  type OrderResponse,
} from "@/lib/api";

type OrderFailedSearch = {
  orderId?: string | undefined;
};

export const Route = createFileRoute("/order-failed")({
  ssr: false,
  validateSearch: (search: Record<string, unknown>): OrderFailedSearch => ({
    orderId: typeof search["orderId"] === "string" ? search["orderId"] : undefined,
  }),
  head: () => ({
    meta: [
      { title: "Payment failed — Pawgangs" },
      { name: "robots", content: "noindex" },
    ],
  }),
  component: OrderFailedRoute,
});

export function OrderFailedView({ orderId }: { orderId?: string | undefined }) {
  const navigate = useNavigate();
  const [order, setOrder] = useState<OrderResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(orderId));
  const [retrying, setRetrying] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadOrder = useCallback(async () => {
    if (!orderId) {
      setLoading(false);
      return;
    }
    setLoading(true);
    setErrorMsg(null);
    try {
      const fetched = await getOrder(orderId);
      setOrder(fetched);
    } catch (err) {
      setOrder(null);
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to verify order details right now.",
      );
    } finally {
      setLoading(false);
    }
  }, [orderId]);

  useEffect(() => {
    void loadOrder();
  }, [loadOrder]);

  if (loading) {
    return (
      <div className="container-site max-w-xl py-24 text-center" data-testid="order-failed-loading">
        <Loader2 className="mx-auto size-10 animate-spin text-primary" />
        <p className="mt-4 text-sm text-muted-foreground">
          Checking payment status...
        </p>
      </div>
    );
  }

  // Never show a captured/paid order as failed
  if (order && order.payment_status === "captured") {
    return (
      <div className="container-site max-w-xl py-20 text-center" data-testid="order-failed-already-paid">
        <CheckCircle2 className="mx-auto size-14 text-success" />
        <h1 className="display-lg mt-6">Payment already confirmed</h1>
        <p className="mt-3 text-sm text-muted-foreground">
          Order <span className="font-semibold text-ink">{order.order_number}</span> has
          already been paid and confirmed.
        </p>
        <div className="mt-8 flex flex-wrap justify-center gap-3">
          <Button asChild size="lg">
            <Link to="/order-placed" search={{ orderId: order.id }}>
              View confirmed order
            </Link>
          </Button>
          <Button asChild size="lg" variant="soft">
            <Link to="/collars">Continue shopping</Link>
          </Button>
        </div>
      </div>
    );
  }

  const canRetry = Boolean(
    order &&
      order.payment_status !== "captured" &&
      order.order_status !== "cancelled",
  );

  async function handleRetryPayment() {
    if (!order || retrying) return;
    setRetrying(true);
    setErrorMsg(null);
    try {
      const initRes = await initiateOrderPayment(order.id, `retry-${crypto.randomUUID()}`);
      const payload = initRes.provider_checkout_payload;
      if (payload.provider === "mock") {
        const verifyRes = await verifyOrderPayment(order.id, {
          provider_order_id: payload.provider_order_id,
          provider_payment_id: `mock_pay_retry_${Date.now()}`,
          mock_outcome: "success",
        });
        if (verifyRes.verified) {
          await navigate({ to: "/order-placed", search: { orderId: order.id } });
          return;
        }
      } else if (payload.provider === "razorpay" && typeof window !== "undefined" && window.Razorpay && payload.key_id) {
        const rzp = new window.Razorpay({
          key: payload.key_id,
          amount: payload.amount_minor_units,
          currency: payload.currency,
          name: "Pawgangs",
          description: `Order ${order.order_number}`,
          order_id: payload.provider_order_id,
          handler: async (response) => {
            const verifyRes = await verifyOrderPayment(order.id, {
              provider_order_id: response.razorpay_order_id,
              provider_payment_id: response.razorpay_payment_id,
              signature: response.razorpay_signature,
            });
            if (verifyRes.verified) {
              await navigate({ to: "/order-placed", search: { orderId: order.id } });
            } else {
              await loadOrder();
            }
          },
        });
        rzp.open();
        return;
      }
      await loadOrder();
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to retry payment right now. Please return to checkout.",
      );
    } finally {
      setRetrying(false);
    }
  }

  return (
    <div className="container-site max-w-xl py-20 text-center" data-testid="order-failed-view">
      <div className="mx-auto grid size-14 place-items-center rounded-full bg-destructive/10 text-destructive">
        <AlertTriangle className="size-7" />
      </div>
      <h1 className="display-lg mt-6">Payment could not be completed</h1>
      <p className="mt-3 text-muted-foreground">
        Your payment attempt was unsuccessful and your order has not been confirmed.
        No successful charge was verified.
      </p>

      {order && (
        <div className="mt-6 rounded-2xl border border-border bg-card p-5 text-left text-sm">
          <div className="flex justify-between">
            <span className="text-muted-foreground">Order reference</span>
            <span className="font-semibold text-ink">{order.order_number}</span>
          </div>
          <div className="mt-2 flex justify-between">
            <span className="text-muted-foreground">Amount</span>
            <span className="font-semibold text-ink">
              {formatMinorCurrency(order.total_minor_units, order.currency)}
            </span>
          </div>
          <div className="mt-2 flex justify-between">
            <span className="text-muted-foreground">Payment status</span>
            <span className="font-medium capitalize text-destructive">
              {order.payment_status}
            </span>
          </div>
        </div>
      )}

      {errorMsg && (
        <p className="mt-4 text-xs text-muted-foreground" role="alert">
          {errorMsg}
        </p>
      )}

      <div className="mt-8 flex flex-wrap justify-center gap-3">
        {canRetry && (
          <Button size="lg" onClick={() => void handleRetryPayment()} disabled={retrying}>
            {retrying ? (
              <>
                <Loader2 className="size-4 animate-spin" /> Retrying...
              </>
            ) : (
              <>
                <RefreshCw className="size-4" /> Retry payment
              </>
            )}
          </Button>
        )}
        <Button asChild size="lg" variant={canRetry ? "outline" : "default"}>
          <Link to="/checkout">
            <ArrowLeft className="size-4" /> Return to cart
          </Link>
        </Button>
        <Button asChild size="lg" variant="soft">
          <Link to="/collars">Continue shopping</Link>
        </Button>
      </div>
    </div>
  );
}

function OrderFailedRoute() {
  const { orderId } = Route.useSearch();
  return (
    <SiteLayout>
      <OrderFailedView orderId={orderId} />
    </SiteLayout>
  );
}
