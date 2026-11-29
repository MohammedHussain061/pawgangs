import type { ReactNode } from "react";
import { Link } from "@tanstack/react-router";
import { Logo } from "./Logo";

export function SiteFooter() {
  return (
    <footer className="bg-charcoal text-charcoal-foreground">
      <div className="container-site grid gap-12 py-16 md:grid-cols-[1.4fr_1fr_1fr_1fr]">
        <div className="max-w-sm">
          <Logo tone="light" />
          <p className="mt-4 font-serif text-xl leading-snug">A little tag. A way back home.</p>
          <p className="mt-3 text-sm text-charcoal-foreground/75">
            Privacy-first smart NFC tags and QR recovery for pets across India.
          </p>
        </div>
        <FooterCol title="Shop">
          <FooterLink to="/collars">All collars</FooterLink>
          <Link to="/collars/$slug" params={{ slug: "powder-blue" }} className="footer-link">
            Powder blue
          </Link>
          <Link to="/collars/$slug" params={{ slug: "blush-pink" }} className="footer-link">
            Blush pink
          </Link>
          <Link to="/collars/$slug" params={{ slug: "charcoal" }} className="footer-link">
            Charcoal
          </Link>
        </FooterCol>
        <FooterCol title="Help">
          <FooterLink to="/find">Found a pet?</FooterLink>
          <Link to="/" hash="how" className="footer-link">
            How it works
          </Link>
          <Link to="/" hash="faq" className="footer-link">
            FAQ
          </Link>
        </FooterCol>
        <FooterCol title="Pawgangs">
          <FooterLink to="/about">Our story</FooterLink>
          <FooterLink to="/sign-in">Sign in</FooterLink>
          <FooterLink to="/dashboard">Pet dashboard</FooterLink>
          <FooterLink to="/terms">Terms of Service</FooterLink>
          <FooterLink to="/privacy">Privacy Policy</FooterLink>
        </FooterCol>
      </div>
      <div className="border-t border-charcoal-foreground/10">
        <div className="container-site flex flex-col items-center justify-between gap-4 py-6 text-sm text-charcoal-foreground/70 sm:flex-row">
          <p>© {new Date().getFullYear()} Pawgangs. Made with love for pets in India.</p>
          <div className="flex items-center gap-4 text-xs">
            <Link to="/terms" className="hover:underline">
              Terms
            </Link>
            <Link to="/privacy" className="hover:underline">
              Privacy
            </Link>
          </div>
        </div>
      </div>
    </footer>
  );
}

function FooterCol({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h2 className="sr-only">{title}</h2>
      <h3 className="text-sm font-semibold tracking-normal text-charcoal-foreground" aria-hidden="true">{title}</h3>
      <div className="mt-4 flex flex-col gap-3 text-sm">{children}</div>
    </div>
  );
}

function FooterLink({
  to,
  children,
}: {
  to: "/collars" | "/find" | "/about" | "/sign-in" | "/dashboard" | "/terms" | "/privacy";
  children: ReactNode;
}) {
  return (
    <Link to={to} className="footer-link">
      {children}
    </Link>
  );
}
