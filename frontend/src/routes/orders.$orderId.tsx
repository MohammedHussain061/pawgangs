import { useQuery } from "@tanstack/react-query";
import { createFileRoute, Link, redirect } from "@tanstack/react-router";
import { AlertCircle, ArrowLeft, Loader2 } from "lucide-react";
import { SiteLayout } from "@/components/site/SiteLayout";
import { Button } from "@/components/ui/button";
import {
  AUTH_QUERY_KEY,
  formatMinorCurrency,
  getCurrentUser,
  getOrder,
  sanitizeRedirectUrl,
} from "@/lib/api";
import { fetchCurrentUserServer } from "@/lib/api/auth-server";

export const Route = createFileRoute("/orders/$orderId")({
  beforeLoad: async ({ context, location }) => {
    const user = await context.queryClient.ensureQueryData({
      queryKey: AUTH_QUERY_KEY,
      queryFn: async () => {
        if (typeof window === "undefined") {
          return await fetchCurrentUserServer();
        }
        return await getCurrentUser();
      },
      staleTime: 60 * 1000,
    });

    if (!user) {
      const safeRedirect = sanitizeRedirectUrl(location.href) ?? "/dashboard";
      throw redirect({ to: "/sign-in", search: { redirect: safeRedirect } });
    }
    return { user };
  },
  head: () => ({
    meta: [{ title: "Order details — Pawgangs" }],
  }),
  component: OrderDetailPage,
});

function OrderDetailPage() {
  const { orderId } = Route.useParams();
  const orderQuery = useQuery({
    queryKey: ["orders", orderId],
    queryFn: () => getOrder(orderId),
  });

  return (
    <SiteLayout>
      <section className="container-site max-w-3xl py-12 lg:py-16">
        <Link
          to="/dashboard"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-ink"
        >
          <ArrowLeft className="size-4" /> Back to dashboard
        </Link>

        {orderQuery.isLoading ? (
          <div className="flex items-center justify-center py-20 text-muted-foreground">
            <Loader2 className="mr-2 size-6 animate-spin" /> Loading order...
          </div>
        ) : orderQuery.isError || !orderQuery.data ? (
          <div
            role="alert"
            className="mt-8 rounded-3xl border border-destructive/20 bg-destructive/10 p-8 text-center text-destructive"
          >
            <AlertCircle className="mx-auto mb-2 size-6" />
            <p>Order not found or you do not have permission to view it.</p>
            <Button asChild variant="outline" size="sm" className="mt-4">
              <Link to="/collars">Browse collars</Link>
            </Button>
          </div>
        ) : (
          <div className="mt-6 rounded-3xl border border-border bg-card p-8">
            <div className="flex flex-wrap items-baseline justify-between gap-4">
              <div>
                <span className="eyebrow">Order #{orderQuery.data.order_number}</span>
                <h1 className="mt-1 text-3xl font-extrabold">
                  {formatMinorCurrency(orderQuery.data.total_minor_units, orderQuery.data.currency)}
                </h1>
              </div>
              <span className="rounded-full bg-secondary px-3 py-1 text-xs font-semibold text-ink">
                {orderQuery.data.order_status} · {orderQuery.data.payment_status}
              </span>
            </div>

            <ul className="mt-6 divide-y divide-border">
              {orderQuery.data.items.map((item) => (
                <li key={item.id} className="flex items-center justify-between py-3 text-sm">
                  <div>
                    <p className="font-semibold text-ink">{item.product_name_snapshot}</p>
                    <p className="text-muted-foreground">
                      {item.selected_colour} · Size {item.selected_size} × {item.quantity}
                    </p>
                  </div>
                  <span className="font-bold text-ink">
                    {formatMinorCurrency(item.total_minor_units, orderQuery.data.currency)}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
      </section>
    </SiteLayout>
  );
}
