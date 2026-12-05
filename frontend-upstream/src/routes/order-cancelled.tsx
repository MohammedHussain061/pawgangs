import { useCallback, useEffect, useState } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import {
  ArrowLeft,
  CheckCircle2,
  Loader2,
  XCircle,
} from "lucide-react";

import { SiteLayout } from "@/components/site/SiteLayout";
import { Button } from "@/components/ui/button";
import { ApiError, getOrder, type OrderResponse } from "@/lib/api";

type OrderCancelledSearch = {
  orderId?: string | undefined;
};

export const Route = createFileRoute("/order-cancelled")({
  ssr: false,
  validateSearch: (search: Record<string, unknown>): OrderCancelledSearch => ({
    orderId: typeof search["orderId"] === "string" ? search["orderId"] : undefined,
  }),
  head: () => ({
    meta: [
      { title: "Order cancelled — Pawgangs" },
      { name: "robots", content: "noindex" },
    ],
  }),
  component: OrderCancelledRoute,
});

export function OrderCancelledView({ orderId }: { orderId?: string | undefined }) {
  const [order, setOrder] = useState<OrderResponse | null>(null);
  const [loading, setLoading] = useState(Boolean(orderId));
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
      <div className="container-site max-w-xl py-24 text-center" data-testid="order-cancelled-loading">
        <Loader2 className="mx-auto size-10 animate-spin text-primary" />
        <p className="mt-4 text-sm text-muted-foreground">
          Checking order status...
        </p>
      </div>
    );
  }

  // Never show a captured/paid order as cancelled
  if (order && order.payment_status === "captured") {
    return (
      <div className="container-site max-w-xl py-20 text-center" data-testid="order-cancelled-already-paid">
        <CheckCircle2 className="mx-auto size-14 text-success" />
        <h1 className="display-lg mt-6">Payment already confirmed</h1>
        <p className="mt-3 text-sm text-muted-foreground">
          Order <span className="font-semibold text-ink">{order.order_number}</span> was
          completed and confirmed.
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

  const isBackendCancelled = Boolean(
    order &&
      (order.payment_status === "cancelled" || order.order_status === "cancelled"),
  );

  return (
    <div className="container-site max-w-xl py-20 text-center" data-testid="order-cancelled-view">
      <div className="mx-auto grid size-14 place-items-center rounded-full bg-muted text-muted-foreground">
        <XCircle className="size-7" />
      </div>
      <h1 className="display-lg mt-6">
        {isBackendCancelled ? "Checkout cancelled" : "Payment not completed"}
      </h1>
      <p className="mt-3 text-muted-foreground">
        {isBackendCancelled
          ? "Your payment attempt was cancelled. No charge was confirmed, and you can return to your cart whenever you’re ready."
          : "This checkout attempt was not completed. Your cart items remain available if you’d like to try again."}
      </p>

      {order && (
        <div className="mt-6 rounded-2xl border border-border bg-card p-5 text-left text-sm">
          <div className="flex justify-between">
            <span className="text-muted-foreground">Order reference</span>
            <span className="font-semibold text-ink">{order.order_number}</span>
          </div>
          <div className="mt-2 flex justify-between">
            <span className="text-muted-foreground">Recorded status</span>
            <span className="font-medium capitalize text-ink">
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
        <Button asChild size="lg">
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

function OrderCancelledRoute() {
  const { orderId } = Route.useSearch();
  return (
    <SiteLayout>
      <OrderCancelledView orderId={orderId} />
    </SiteLayout>
  );
}
