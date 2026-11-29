import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import {
  AlertCircle,
  ArrowLeft,
  Check,
  Loader2,
  Minus,
  Plus,
  ShieldCheck,
  ShoppingBag,
  Truck,
  Zap,
} from "lucide-react";
import { toast } from "sonner";
import collarInk from "@/assets/collar-ink.webp";
import collarRose from "@/assets/collar-rose.webp";
import collarSky from "@/assets/collar-sky.webp";
import { CartSheet } from "@/components/commerce/CartSheet";
import { SiteLayout } from "@/components/site/SiteLayout";
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  AUTH_QUERY_KEY,
  CART_QUERY_KEY,
  addCartItem,
  formatMinorCurrency,
  getCurrentUser,
  getProduct,
  resolveMediaUrl,
} from "@/lib/api";
import { cn } from "@/lib/utils";

export const Route = createFileRoute("/collars/$slug")({
  head: ({ params }) => ({
    meta: [
      { title: `${params.slug} smart collar — Pawgangs` },
      { name: "description", content: "Pawgangs smart collar with built-in NFC recovery tag." },
    ],
  }),
  component: CollarPage,
});

function fallbackImage(slug: string): string {
  if (slug.includes("rose") || slug.includes("blush")) return collarRose;
  if (slug.includes("ink") || slug.includes("charcoal")) return collarInk;
  return collarSky;
}

function CollarPage() {
  const { slug } = Route.useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const productQuery = useQuery({
    queryKey: ["product", slug],
    queryFn: () => getProduct(slug),
  });

  const authQuery = useQuery({
    queryKey: AUTH_QUERY_KEY,
    queryFn: () => getCurrentUser(),
    retry: false,
  });

  const product = productQuery.data;
  const [selectedColour, setSelectedColour] = useState<string>("");
  const [selectedSize, setSelectedSize] = useState<string>("");
  const [qty, setQty] = useState(1);
  const [activeImageIdx, setActiveImageIdx] = useState(0);
  const [cartOpen, setCartOpen] = useState(false);

  useEffect(() => {
    if (!product) return;
    const firstVariant = product.variants.find((v) => v.is_active) ?? product.variants[0];
    if (firstVariant) {
      setSelectedColour((prev) => prev || firstVariant.colour);
      setSelectedSize((prev) => prev || firstVariant.size);
    }
  }, [product]);

  const activeVariant = useMemo(() => {
    if (!product) return undefined;
    return (
      product.variants.find(
        (v) => v.colour === selectedColour && v.size === selectedSize && v.is_active,
      ) ??
      product.variants.find((v) => v.size === selectedSize && v.is_active) ??
      product.variants[0]
    );
  }, [product, selectedColour, selectedSize]);

  const addToCartMutation = useMutation({
    mutationFn: ({ variantId, quantity }: { variantId: string; quantity: number }) =>
      addCartItem(variantId, quantity),
    onSuccess: (updatedCart) => {
      queryClient.setQueryData(CART_QUERY_KEY, updatedCart);
      toast.success("Added to cart");
      setCartOpen(true);
    },
    onError: (err: unknown) => {
      if (err instanceof ApiError && err.status === 401) {
        void navigate({ to: "/sign-in", search: { redirect: `/collars/${slug}` } });
        return;
      }
      toast.error(err instanceof ApiError ? err.message : "Could not add collar to cart.");
    },
  });

  function handleAddToCart() {
    if (!activeVariant) return;
    if (!authQuery.data) {
      void navigate({ to: "/sign-in", search: { redirect: `/collars/${slug}` } });
      return;
    }
    addToCartMutation.mutate({ variantId: activeVariant.id, quantity: qty });
  }

  if (productQuery.isLoading) {
    return (
      <SiteLayout>
        <div className="container-site flex items-center justify-center py-32 text-muted-foreground">
          <Loader2 className="mr-2 size-6 animate-spin" /> Loading collar details...
        </div>
      </SiteLayout>
    );
  }

  if (productQuery.isError || !product) {
    return (
      <SiteLayout>
        <div className="container-site py-32 text-center">
          <AlertCircle className="mx-auto mb-3 size-8 text-danger" />
          <h1 className="display-lg">We couldn’t find that collar.</h1>
          <Button asChild className="mt-8" size="lg">
            <Link to="/collars">See all collars</Link>
          </Button>
        </div>
      </SiteLayout>
    );
  }

  const gallery = [
    ...(product.gallery_urls.length > 0
      ? product.gallery_urls.map((u) => resolveMediaUrl(u) ?? fallbackImage(product.slug))
      : [resolveMediaUrl(product.image_url) ?? fallbackImage(product.slug)]),
  ];
  const mainImage = gallery[activeImageIdx] ?? gallery[0] ?? fallbackImage(product.slug);

  return (
    <SiteLayout>
      <div className="container-site flex items-center justify-between pt-6">
        <Link
          to="/collars"
          className="inline-flex items-center gap-1.5 text-sm font-medium text-muted-foreground hover:text-ink"
        >
          <ArrowLeft className="size-4" /> All collars
        </Link>
        <CartSheet open={cartOpen} onOpenChange={setCartOpen} enabled={Boolean(authQuery.data)} />
      </div>

      <section className="container-site grid gap-10 py-8 lg:grid-cols-[1.1fr_0.9fr] lg:gap-16 lg:py-12">
        <div>
          <div className="overflow-hidden rounded-[2rem] bg-tile-sky">
            <img
              src={mainImage}
              alt={`${product.name} Pawgangs collar`}
              className="aspect-square w-full object-cover"
            />
          </div>
          {gallery.length > 1 && (
            <div className="mt-4 grid grid-cols-4 gap-3">
              {gallery.map((img, i) => (
                <button
                  key={`${img}-${i}`}
                  type="button"
                  onClick={() => setActiveImageIdx(i)}
                  aria-label={`Show image ${i + 1}`}
                  className={cn(
                    "overflow-hidden rounded-2xl border-2 transition-all",
                    i === activeImageIdx
                      ? "border-primary"
                      : "border-transparent opacity-70 hover:opacity-100",
                  )}
                >
                  <img src={img} alt="" className="aspect-square w-full object-cover" />
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="lg:sticky lg:top-24 lg:self-start">
          <span className="eyebrow">{product.category}</span>
          <h1 className="mt-3 text-5xl font-extrabold tracking-tight">{product.name}</h1>
          {product.tagline && (
            <p className="mt-3 text-lg text-muted-foreground">{product.tagline}</p>
          )}

          {activeVariant && (
            <>
              <p className="mt-6 font-display text-3xl font-extrabold text-ink">
                {formatMinorCurrency(activeVariant.price_minor_units, activeVariant.currency)}
              </p>
              <p className="text-sm text-muted-foreground">
                SKU {activeVariant.sku} ·{" "}
                {activeVariant.in_stock ? "In stock" : "Currently out of stock"}
              </p>
            </>
          )}

          {product.available_colours.length > 0 && (
            <div className="mt-8">
              <p className="text-sm font-semibold text-ink">Colour</p>
              <div className="mt-3 flex flex-wrap gap-2">
                {product.available_colours.map((c) => (
                  <button
                    key={c}
                    type="button"
                    onClick={() => setSelectedColour(c)}
                    className={cn(
                      "rounded-xl border px-3.5 py-2 text-sm font-medium transition-all",
                      selectedColour === c
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-card hover:border-primary/40",
                    )}
                  >
                    {c}
                  </button>
                ))}
              </div>
            </div>
          )}

          {product.available_sizes.length > 0 && (
            <div className="mt-6">
              <p className="text-sm font-semibold text-ink">Size</p>
              <div className="mt-3 grid grid-cols-4 gap-2">
                {product.available_sizes.map((s) => (
                  <button
                    key={s}
                    type="button"
                    onClick={() => setSelectedSize(s)}
                    aria-pressed={selectedSize === s}
                    className={cn(
                      "rounded-xl border px-2 py-3 text-center font-display font-bold transition-all",
                      selectedSize === s
                        ? "border-primary bg-primary text-primary-foreground"
                        : "border-border bg-card hover:border-primary/40",
                    )}
                  >
                    {s}
                  </button>
                ))}
              </div>
            </div>
          )}

          <div className="mt-8 flex gap-3">
            <div className="flex items-center rounded-xl border border-border bg-card">
              <button
                type="button"
                className="grid size-12 place-items-center text-ink"
                onClick={() => setQty((q) => Math.max(1, q - 1))}
                aria-label="Decrease quantity"
              >
                <Minus className="size-4" />
              </button>
              <span className="w-8 text-center font-display font-bold text-ink" aria-live="polite">
                {qty}
              </span>
              <button
                type="button"
                className="grid size-12 place-items-center text-ink"
                onClick={() => setQty((q) => Math.min(9, q + 1))}
                aria-label="Increase quantity"
              >
                <Plus className="size-4" />
              </button>
            </div>
            <Button
              size="lg"
              className="h-12 flex-1 gap-2"
              disabled={!activeVariant || !activeVariant.in_stock || addToCartMutation.isPending}
              onClick={handleAddToCart}
            >
              {addToCartMutation.isPending ? (
                <>
                  <Loader2 className="size-4 animate-spin" /> Adding...
                </>
              ) : (
                <>
                  <ShoppingBag className="size-4" />
                  {activeVariant?.in_stock ? "Add to cart" : "Out of stock"}
                </>
              )}
            </Button>
          </div>

          <div className="mt-4 rounded-2xl border border-border bg-secondary p-4 text-xs text-foreground">
            Online checkout and payment processing are not yet available. You can save collars to
            your cart, and no charges can be placed until checkout opens.
          </div>

          {product.highlights.length > 0 && (
            <ul className="mt-8 space-y-2.5">
              {product.highlights.map((h) => (
                <li key={h} className="flex items-center gap-3 text-[15px]">
                  <Check className="size-4 text-success" strokeWidth={3} /> {h}
                </li>
              ))}
            </ul>
          )}

          <div className="mt-8 grid grid-cols-3 gap-3 text-center text-xs">
            {[
              { icon: Zap, label: "No battery" },
              { icon: ShieldCheck, label: "Privacy first" },
              { icon: Truck, label: "Ships across India" },
            ].map(({ icon: Icon, label }) => (
              <div key={label} className="rounded-2xl bg-muted p-4">
                <Icon className="mx-auto size-5 text-ink" />
                <p className="mt-2 font-medium text-foreground">{label}</p>
              </div>
            ))}
          </div>

          <Accordion type="single" collapsible className="mt-8">
            <AccordionItem value="about">
              <AccordionTrigger className="font-display text-base font-bold text-ink hover:no-underline">
                About this collar
              </AccordionTrigger>
              <AccordionContent className="text-[15px] leading-relaxed text-muted-foreground">
                {product.description}
              </AccordionContent>
            </AccordionItem>
            <AccordionItem value="box">
              <AccordionTrigger className="font-display text-base font-bold text-ink hover:no-underline">
                What’s in the box
              </AccordionTrigger>
              <AccordionContent className="text-[15px] leading-relaxed text-muted-foreground">
                Pawgangs collar with smart tag attached, printed collar ID card and a quick-start
                guide.
              </AccordionContent>
            </AccordionItem>
            <AccordionItem value="setup" className="border-b-0">
              <AccordionTrigger className="font-display text-base font-bold text-ink hover:no-underline">
                Setting it up
              </AccordionTrigger>
              <AccordionContent className="text-[15px] leading-relaxed text-muted-foreground">
                Tap the tag with your phone, create your account and add your pet’s details. It
                takes about two minutes.
              </AccordionContent>
            </AccordionItem>
          </Accordion>
        </div>
      </section>
    </SiteLayout>
  );
}
