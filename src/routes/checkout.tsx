import { useState, type FormEvent } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { ArrowLeft, CheckCircle2, CreditCard, Landmark, Lock, Minus, Plus, ShoppingBag, Smartphone, Trash2, Wallet } from "lucide-react";
import { SiteLayout } from "@/components/site/SiteLayout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cartActions, useCart } from "@/hooks/use-cart";
import { cartTotals, lineKey } from "@/lib/cart";
import { formatINR, getCollar, tileClass } from "@/lib/catalog";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/checkout")({
  head: () => ({
    meta: [
      { title: "Checkout â€” Pawgangs" },
      { name: "description", content: "Review your Pawgangs collars, add delivery details and pay securely with Razorpay." },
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

const FIELDS = [
  { id: "name", label: "Full name", autoComplete: "name", span: 2 },
  { id: "phone", label: "Mobile number", autoComplete: "tel", type: "tel", span: 1 },
  { id: "email", label: "Email", autoComplete: "email", type: "email", span: 1 },
  { id: "address", label: "House no., street, area", autoComplete: "street-address", span: 2 },
  { id: "city", label: "City", autoComplete: "address-level2", span: 1 },
  { id: "state", label: "State", autoComplete: "address-level1", span: 1 },
  { id: "pincode", label: "PIN code", autoComplete: "postal-code", inputMode: "numeric", pattern: "[0-9]{6}", span: 1 },
] as const;

function CheckoutPage() {
  const lines = useCart();
  const totals = cartTotals(lines);
  const [method, setMethod] = useState<string>("upi");
  const [placed, setPlaced] = useState<{ id: string; total: number } | null>(null);

  function pay(e: FormEvent) {
    e.preventDefault();
    // Frontend preview only: Razorpay is not connected, so no payment is taken.
    setPlaced({ id: `FUR-${Math.floor(100000 + Math.random() * 900000)}`, total: totals.total });
    cartActions.clear();
  }

  if (placed) {
    return (
      <SiteLayout>
        <div className="container-site max-w-xl py-24 text-center">
          <CheckCircle2 className="mx-auto size-14 text-success" />
          <h1 className="display-lg mt-6">Order preview complete</h1>
          <p className="mt-4 text-muted-foreground">
            Order <span className="font-semibold text-ink">{placed.id}</span> Â· {formatINR(placed.total)}
          </p>
          <p className="mt-2 text-sm text-muted-foreground">
            This is a design preview â€” no payment was taken. Real Razorpay payments switch on once your account is connected.
          </p>
          <Button asChild size="lg" className="mt-8">
            <Link to="/collars">Back to collars</Link>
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

  return (
    <SiteLayout>
      <div className="container-site pt-6">
        <Link to="/collars" className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-ink">
          <ArrowLeft className="size-4" /> Continue shopping
        </Link>
        <h1 className="mt-4 text-4xl font-extrabold tracking-tight sm:text-5xl">Checkout</h1>
      </div>
      <form onSubmit={pay} className="container-site grid gap-10 py-10 lg:grid-cols-[1.15fr_0.85fr] lg:gap-14">
        <div className="space-y-10">
          <section>
            <h2 className="text-xl font-bold">1. Delivery details</h2>
            <div className="mt-5 grid gap-4 rounded-3xl border border-border bg-card p-6 sm:grid-cols-2">
              {FIELDS.map((f) => (
                <div key={f.id} className={cn("grid gap-2", f.span === 2 && "sm:col-span-2")}>
                  <Label htmlFor={f.id}>{f.label}</Label>
                  <Input
                    id={f.id}
                    name={f.id}
                    required
                    autoComplete={f.autoComplete}
                    type={"type" in f ? f.type : "text"}
                    inputMode={"inputMode" in f ? f.inputMode : undefined}
                    pattern={"pattern" in f ? f.pattern : undefined}
                    className="h-11"
                  />
                </div>
              ))}
            </div>
          </section>

          <section>
            <h2 className="text-xl font-bold">2. Payment</h2>
            <div className="mt-5 rounded-3xl border border-border bg-card p-6">
              <div className="flex items-center justify-between gap-3">
                <p className="text-sm text-muted-foreground">Secured by <span className="font-bold text-ink">Razorpay</span></p>
                <Lock className="size-4 shrink-0 text-muted-foreground" />
              </div>
              <div role="radiogroup" aria-label="Payment method" className="mt-4 grid gap-3 sm:grid-cols-2">
                {METHODS.map(({ id, label, hint, icon: Icon }) => (
                  <button
                    key={id}
                    type="button"
                    role="radio"
                    aria-checked={method === id}
                    onClick={() => setMethod(id)}
                    className={cn(
                      "flex items-center gap-3 rounded-2xl border p-4 text-left transition-all",
                      method === id ? "border-primary bg-primary/5 ring-2 ring-primary" : "border-border hover:border-primary/40",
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
              <p className="mt-4 text-xs text-muted-foreground">You'll complete payment in the secure Razorpay window.</p>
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
                    <img src={c.image} alt="" className={cn("size-20 shrink-0 rounded-2xl object-cover", tileClass[c.tile])} />
                    <div className="min-w-0 flex-1">
                      <div className="flex justify-between gap-2">
                        <p className="truncate font-semibold text-ink">{c.name}</p>
                        <p className="shrink-0 font-display font-bold text-ink">{formatINR(c.price * l.qty)}</p>
                      </div>
                      <p className="text-sm text-muted-foreground">Size {l.size}</p>
                      <div className="mt-2 flex items-center gap-2">
                        <div className="flex items-center rounded-lg border border-border">
                          <button type="button" className="grid size-8 place-items-center" aria-label={`Decrease ${c.name}`} onClick={() => cartActions.setQty(key, l.qty - 1)}>
                            <Minus className="size-3.5" />
                          </button>
                          <span className="w-6 text-center text-sm font-bold">{l.qty}</span>
                          <button type="button" className="grid size-8 place-items-center" aria-label={`Increase ${c.name}`} onClick={() => cartActions.setQty(key, l.qty + 1)}>
                            <Plus className="size-3.5" />
                          </button>
                        </div>
                        <button type="button" className="grid size-8 place-items-center text-muted-foreground hover:text-ink" aria-label={`Remove ${c.name}`} onClick={() => cartActions.setQty(key, 0)}>
                          <Trash2 className="size-4" />
                        </button>
                      </div>
                    </div>
                  </li>
                );
              })}
            </ul>
            <dl className="mt-2 space-y-2 border-t border-border pt-4 text-sm">
              <div className="flex justify-between"><dt className="text-muted-foreground">Subtotal</dt><dd>{formatINR(totals.subtotal)}</dd></div>
              <div className="flex justify-between"><dt className="text-muted-foreground">Delivery</dt><dd className="text-success">Free</dd></div>
              <div className="flex justify-between pt-2 text-lg font-bold text-ink"><dt>Total</dt><dd className="font-display">{formatINR(totals.total)}</dd></div>
            </dl>
            <p className="mt-1 text-xs text-muted-foreground">Inclusive of taxes</p>
            <Button type="submit" size="lg" className="mt-6 h-12 w-full">
              <Lock /> Pay {formatINR(totals.total)}
            </Button>
          </div>
        </aside>
      </form>
    </SiteLayout>
  );
}

