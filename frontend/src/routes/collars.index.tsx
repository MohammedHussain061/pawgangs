import { useQuery } from "@tanstack/react-query";
import { createFileRoute, Link } from "@tanstack/react-router";
import {
  AlertCircle,
  ArrowRight,
  Loader2,
  Package,
  RotateCcw,
  ShieldCheck,
  Truck,
} from "lucide-react";
import flatlay from "@/assets/collars-flatlay.webp";
import collarInk from "@/assets/collar-ink.webp";
import collarRose from "@/assets/collar-rose.webp";
import collarSky from "@/assets/collar-sky.webp";
import { SiteLayout } from "@/components/site/SiteLayout";
import { Button } from "@/components/ui/button";
import { COLLAR_SIZES } from "@/lib/catalog";
import { PRODUCTS_QUERY_KEY, formatMinorCurrency, listProducts, resolveMediaUrl } from "@/lib/api";

export const Route = createFileRoute("/collars/")({
  head: () => ({
    meta: [
      { title: "Smart collars — Pawgangs" },
      {
        name: "description",
        content:
          "Shop Pawgangs smart collars in powder blue, blush pink and charcoal. Every collar includes an NFC smart tag.",
      },
      { property: "og:title", content: "Smart collars — Pawgangs" },
      {
        property: "og:description",
        content:
          "Three colours, one promise: a way back home. Every collar includes the Pawgangs smart tag.",
      },
      { property: "og:type", content: "website" },
      { name: "twitter:card", content: "summary_large_image" },
    ],
  }),
  component: CollarsPage,
});

const PERKS = [
  {
    icon: Package,
    title: "Smart tag included",
    body: "Every collar ships with its NFC tag attached.",
  },
  {
    icon: ShieldCheck,
    title: "Set up in 2 minutes",
    body: "Tap the tag with your phone to register.",
  },
  { icon: Truck, title: "Ships across India", body: "Carefully packed and tracked to your door." },
  { icon: RotateCcw, title: "Easy size exchange", body: "Wrong fit? We’ll help you swap it." },
];

function fallbackProductImage(slug: string): string {
  if (slug.includes("rose") || slug.includes("blush")) return collarRose;
  if (slug.includes("ink") || slug.includes("charcoal")) return collarInk;
  return collarSky;
}

function CollarsPage() {
  const productsQuery = useQuery({
    queryKey: PRODUCTS_QUERY_KEY,
    queryFn: () => listProducts(),
  });

  const products = productsQuery.data?.items ?? [];

  return (
    <SiteLayout>
      <section className="bg-hero -mt-[72px] rounded-b-[2.75rem] pt-[72px]">
        <div className="container-site grid items-center gap-12 pb-16 pt-10 lg:grid-cols-2 lg:pb-20">
          <div>
            <span className="eyebrow">Smart collars</span>
            <h1 className="display-xl mt-4">
              Three colours.{" "}
              <span className="font-serif font-normal tracking-[-0.02em] text-coral">
                One promise.
              </span>
            </h1>
            <p className="mt-6 max-w-md text-lg text-foreground">
              Soft, durable collars with the Pawgangs smart tag built in — so the people who find
              your pet can reach you in seconds.
            </p>
          </div>
          <div className="overflow-hidden rounded-[2.5rem] border-8 border-card shadow-float">
            <img
              src={flatlay}
              alt="Powder blue, blush pink and charcoal Pawgangs collars"
              className="aspect-[4/3] w-full object-cover"
            />
          </div>
        </div>
      </section>

      <section className="py-16 lg:py-24">
        <div className="container-site">
          {productsQuery.isLoading ? (
            <div className="flex items-center justify-center py-16 text-muted-foreground">
              <Loader2 className="mr-2 size-6 animate-spin" /> Loading collars from catalog...
            </div>
          ) : productsQuery.isError ? (
            <div
              role="alert"
              className="mx-auto max-w-xl rounded-3xl border border-destructive/20 bg-destructive/10 p-8 text-center text-sm text-destructive"
            >
              <AlertCircle className="mx-auto mb-2 size-6" />
              <p>Unable to load live collar catalog right now. Please try again shortly.</p>
              <Button
                variant="outline"
                size="sm"
                className="mt-4"
                onClick={() => void productsQuery.refetch()}
              >
                Retry
              </Button>
            </div>
          ) : products.length === 0 ? (
            <div className="rounded-3xl border border-dashed border-border p-12 text-center text-muted-foreground">
              No smart collars are currently published in the catalog.
            </div>
          ) : (
            <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
              {products.map((product) => {
                const imgSrc =
                  resolveMediaUrl(product.image_url) ?? fallbackProductImage(product.slug);
                return (
                  <Link
                    key={product.id}
                    to="/collars/$slug"
                    params={{ slug: product.slug }}
                    className="group block overflow-hidden rounded-3xl border border-border bg-card transition-all duration-300 hover:-translate-y-1 hover:shadow-lift"
                  >
                    <div className="relative aspect-[4/3] overflow-hidden bg-tile-sky">
                      <img
                        src={imgSrc}
                        alt={`${product.name} Pawgangs smart collar`}
                        className="size-full object-cover transition-transform duration-500 group-hover:scale-[1.04]"
                      />
                    </div>
                    <div className="p-6">
                      <div className="flex items-baseline justify-between gap-2">
                        <h2 className="text-xl font-bold">{product.name}</h2>
                        <span className="font-display font-bold text-ink">
                          {formatMinorCurrency(product.min_price_minor_units, product.currency)}
                        </span>
                      </div>
                      <p className="mt-1 text-[15px] text-muted-foreground">
                        {product.tagline ?? product.description}
                      </p>
                      <span className="mt-4 inline-flex items-center gap-1.5 text-sm font-semibold text-ink">
                        View collar{" "}
                        <ArrowRight className="size-4 transition-transform group-hover:translate-x-1" />
                      </span>
                    </div>
                  </Link>
                );
              })}
            </div>
          )}

          <div className="mt-16 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {PERKS.map(({ icon: Icon, title, body }) => (
              <div key={title} className="rounded-3xl border border-border bg-card p-6">
                <span className="grid size-11 place-items-center rounded-xl bg-secondary text-ink">
                  <Icon className="size-5" />
                </span>
                <h3 className="mt-4 text-lg font-bold tracking-tight">{title}</h3>
                <p className="mt-1 text-[15px] text-muted-foreground">{body}</p>
              </div>
            ))}
          </div>

          <div className="mt-16 rounded-3xl border border-border bg-card p-8 sm:p-10">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <span className="eyebrow">Size guide</span>
                <h2 className="mt-2 text-3xl font-bold">Find the right fit.</h2>
              </div>
              <p className="max-w-sm text-sm text-muted-foreground">
                Measure around your pet’s neck and add two fingers’ width for comfort.
              </p>
            </div>
            <div className="mt-8 grid grid-cols-2 gap-3 sm:grid-cols-4">
              {COLLAR_SIZES.map((s) => (
                <div key={s.id} className="rounded-2xl bg-muted p-5 text-center">
                  <p className="font-display text-3xl font-extrabold text-ink">{s.label}</p>
                  <p className="mt-1 text-sm text-muted-foreground">{s.fit}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </section>
    </SiteLayout>
  );
}
