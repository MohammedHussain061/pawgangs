import { useState } from "react";
import { createFileRoute, Link, notFound } from "@tanstack/react-router";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  Loader2,
  MapPin,
  MessageCircle,
  Phone,
  RotateCcw,
  ShieldCheck,
} from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { SiteLayout } from "@/components/site/SiteLayout";
import { Logo, PawMark } from "@/components/site/Logo";
import { ApiError, resolveFinderTag, submitFinderScan, normalizeTagSerial, type FinderPublicProfile } from "@/lib/api";

export const Route = createFileRoute("/tag/$serial")({
  loader: async ({ params }) => {
    const normalized = normalizeTagSerial(params.serial);
    if (!normalized) throw notFound();
    try {
      const profile = await resolveFinderTag(normalized);
      if (!profile.valid) throw notFound();
      return { profile };
    } catch {
      throw notFound();
    }
  },
  head: ({ loaderData }) => {
    const name = loaderData?.profile.pet_name ?? "Found pet";
    return {
      meta: [
        { title: `${name} — Pawgangs tag` },
        { name: "description", content: `Help ${name} get home. Scan their Pawgangs tag to contact the owner.` },
        { property: "og:title", content: `${name} — Pawgangs tag` },
        { property: "og:description", content: `Help ${name} get home. Scan their Pawgangs tag to contact the owner.` },
        { property: "og:type", content: "website" },
        { name: "twitter:card", content: "summary_large_image" },
      ],
    };
  },
  notFoundComponent: () => (
    <SiteLayout>
      <div className="container-site py-32 text-center">
        <ShieldCheck className="mx-auto size-16 text-muted-foreground" />
        <h1 className="display-lg mt-6">Tag not found</h1>
        <p className="mt-4 text-muted-foreground">The collar ID you entered doesn't match any registered Pawgangs tag.</p>
        <Button asChild className="mt-8" size="lg">
          <Link to="/find">Search another collar ID</Link>
        </Button>
      </div>
    </SiteLayout>
  ),
  component: TagProfilePage,
});

const DETAIL_LABELS: Record<string, string> = {
  age_display: "Age",
  gender: "Gender",
  coat_colour: "Coat colour",
  collar_colour: "Collar colour",
  distinguishing_features: "Distinguishing features",
  responds_to_names: "Responds to",
  temperament: "Temperament",
  medical_information: "Medical notes",
  care_instructions: "Care instructions",
  feeding_warnings: "Feeding warnings",
};

function TagProfilePage() {
  const { profile } = Route.useLoaderData();
  const [scanSubmitted, setScanSubmitted] = useState(false);
  const [scanStatusMsg, setScanStatusMsg] = useState<string | null>(null);
  const [scanError, setScanError] = useState<string | null>(null);
  const [isSubmittingLocation, setIsSubmittingLocation] = useState(false);

  const photoSrc = profile.photo_url ? new URL(profile.photo_url, window.location.origin).toString() : null;
  const isLost = profile.status === "lost";
  const detailEntries = Object.entries(profile.public_details ?? {}).filter(
    ([, value]) => value !== null && value !== undefined && String(value).trim() !== "",
  );

  async function recordScanWithConsent(
    consent: "granted" | "denied" | "not_requested",
    coords?: { latitude: number; longitude: number; accuracy_meters?: number },
  ) {
    setIsSubmittingLocation(true);
    setScanError(null);
    try {
      const res = await submitFinderScan(profile.serial, {
        scan_id: profile.scan_id,
        location_consent: consent,
        ...(coords
          ? {
              latitude: coords.latitude,
              longitude: coords.longitude,
              accuracy_meters: coords.accuracy_meters,
            }
          : {}),
      });
      if (res.recorded) {
        setScanSubmitted(true);
        setScanStatusMsg(res.message);
        toast.success(consent === "granted" ? "Approximate area shared" : "Scan recorded", {
          description: res.message,
        });
      }
    } catch (err: unknown) {
      if (err instanceof ApiError && err.status === 429) {
        setScanError("Too many location submissions. Please wait a moment before trying again.");
      } else if (err instanceof ApiError) {
        setScanError(err.message || "Unable to record scan right now.");
      } else {
        setScanError("Network error while recording scan. Please try again.");
      }
    } finally {
      setIsSubmittingLocation(false);
    }
  }

  function handleShareLocation() {
    setScanError(null);
    if (typeof navigator === "undefined" || !("geolocation" in navigator)) {
      setScanError(
        "Geolocation is unavailable in this browser. You can still confirm the scan without sharing location.",
      );
      return;
    }

    setIsSubmittingLocation(true);
    navigator.geolocation.getCurrentPosition(
      (position) => {
        void recordScanWithConsent("granted", {
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          accuracy_meters: position.coords.accuracy,
        });
      },
      (geoErr) => {
        if (geoErr.code === geoErr.PERMISSION_DENIED) {
          setScanError(
            "Location permission was denied. No location was shared — you can still contact the owner directly.",
          );
          void recordScanWithConsent("denied");
          return;
        }
        setIsSubmittingLocation(false);
        const technicalMsg =
          geoErr.code === geoErr.TIMEOUT
            ? "Location lookup timed out. You can try again or confirm the scan without location."
            : "Location is currently unavailable on this device. You can try again or confirm the scan without location.";
        setScanError(technicalMsg);
      },
      {
        enableHighAccuracy: false,
        timeout: 10000,
        maximumAge: 60000,
      },
    );
  }

  return (
    <SiteLayout>
      <div className="container-site py-8 lg:py-12">
        <div className="mx-auto max-w-4xl animate-fade-up overflow-hidden rounded-[2rem] border border-border bg-card shadow-soft">
          <div className="grid md:grid-cols-[0.9fr_1.1fr]">
            <div className="bg-muted flex items-center justify-center">
              {photoSrc ? (
                <img
                  src={photoSrc}
                  alt={profile.pet_name ?? "Found pet"}
                  className="h-full max-h-[480px] w-full object-cover object-top"
                />
              ) : (
                <div className="flex h-64 w-full flex-col items-center justify-center p-8 text-center text-muted-foreground md:h-full">
                  <ShieldCheck className="size-12 opacity-40" />
                  <p className="mt-3 text-sm">No photo shared by owner</p>
                </div>
              )}
            </div>

            <div className="p-8 sm:p-10">
              <div className="flex flex-wrap items-center gap-2">
                <span
                  className={
                    isLost
                      ? "inline-flex items-center gap-1.5 rounded-full bg-danger-soft px-3 py-1 text-xs font-semibold text-danger"
                      : "inline-flex items-center gap-1.5 rounded-full bg-success-soft px-3 py-1 text-xs font-semibold text-success"
                  }
                >
                  <span className={isLost ? "size-1.5 rounded-full bg-danger" : "size-1.5 rounded-full bg-success"} />
                  {isLost ? "Lost pet alert" : "Registered Pawgangs tag"} · {profile.serial}
                </span>
              </div>

              <h2 className="mt-4 text-4xl font-extrabold">
                {profile.pet_name ? `Help ${profile.pet_name} get home.` : "Registered pet found."}
              </h2>
              {(profile.species || profile.breed) && (
                <p className="mt-2 text-muted-foreground capitalize">
                  {[profile.species, profile.breed].filter(Boolean).join(" · ")}
                </p>
              )}

              {isLost && profile.lost_message && (
                <div role="status" className="mt-6 rounded-2xl border border-danger/30 bg-danger-soft p-5">
                  <div className="flex items-start gap-3">
                    <AlertTriangle className="mt-0.5 size-5 shrink-0 text-danger" />
                    <div>
                      <p className="eyebrow text-danger">Owner lost-pet message</p>
                      <p className="mt-1 font-serif text-lg leading-snug text-ink">"{profile.lost_message}"</p>
                    </div>
                  </div>
                </div>
              )}

              {detailEntries.length > 0 && (
                <dl className="mt-6 divide-y divide-border rounded-2xl border border-border bg-background/60 px-4 text-sm">
                  {detailEntries.map(([key, value]) => (
                    <div key={key} className="flex justify-between gap-4 py-2.5">
                      <dt className="text-muted-foreground">{DETAIL_LABELS[key] ?? key.replace(/_/g, " ")}</dt>
                      <dd className="text-right font-medium text-foreground">{String(value)}</dd>
                    </div>
                  ))}
                </dl>
              )}

              {/* Direct owner recovery contact buttons */}
              <div className="mt-6 grid gap-3 sm:grid-cols-2">
                {profile.tel_url ? (
                  <Button asChild size="lg">
                    <a href={profile.tel_url}>
                      <Phone /> Call {profile.primary_phone ?? "owner"}
                    </a>
                  </Button>
                ) : profile.primary_phone ? (
                  <Button size="lg" disabled>
                    <Phone /> {profile.primary_phone}
                  </Button>
                ) : null}

                {profile.whatsapp_url && (
                  <Button asChild size="lg" variant="soft">
                    <a href={profile.whatsapp_url} target="_blank" rel="noopener noreferrer">
                      <MessageCircle /> Message on WhatsApp
                    </a>
                  </Button>
                )}
              </div>

              {/* Privacy-safe geolocation sharing */}
              <div className="mt-6 rounded-2xl bg-secondary p-4">
                <p className="text-sm font-semibold text-ink">Share approximate area (optional)</p>
                <p className="mt-1 text-xs text-muted-foreground">
                  If you allow browser location, Pawgangs generalizes it server-side to at least a 5 km
                  privacy radius. Raw GPS coordinates are never stored.
                </p>

                {scanError && (
                  <div
                    role="alert"
                    className="mt-3 flex items-start gap-2 rounded-xl bg-destructive/10 p-3 text-xs text-destructive"
                  >
                    <AlertCircle className="mt-0.5 size-4 shrink-0" />
                    <span>{scanError}</span>
                  </div>
                )}

                {scanSubmitted ? (
                  <div
                    role="status"
                    className="mt-3 flex items-start gap-2 rounded-xl bg-emerald-500/10 p-3 text-xs text-emerald-800 dark:text-emerald-300"
                  >
                    <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
                    <span>{scanStatusMsg || "Thank you! The owner has been notified of this scan."}</span>
                  </div>
                ) : (
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button
                      type="button"
                      size="sm"
                      variant="default"
                      disabled={isSubmittingLocation}
                      onClick={handleShareLocation}
                    >
                      {isSubmittingLocation ? (
                        <>
                          <Loader2 className="size-3.5 animate-spin" /> Sharing...
                        </>
                      ) : (
                        <>
                          <MapPin className="size-3.5" /> Share approximate location
                        </>
                      )}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={isSubmittingLocation}
                      onClick={() => void recordScanWithConsent("not_requested")}
                    >
                      Confirm scan without location
                    </Button>
                  </div>
                )}
              </div>

              <button
                type="button"
                onClick={() => window.location.href = "/find"}
                className="mt-6 inline-flex items-center gap-1.5 text-sm font-medium text-ink hover:underline"
              >
                <RotateCcw className="size-3.5" /> Search another collar ID
              </button>
            </div>
          </div>
        </div>
      </div>
    </SiteLayout>
  );
}