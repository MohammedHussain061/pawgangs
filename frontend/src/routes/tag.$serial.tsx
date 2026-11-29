import { useEffect, useState } from "react";
import { createFileRoute, Link } from "@tanstack/react-router";
import { AlertCircle, HeartHandshake, Loader2 } from "lucide-react";
import { FinderRecoveryView } from "@/components/finder/FinderRecoveryView";
import { SiteLayout } from "@/components/site/SiteLayout";
import { Button } from "@/components/ui/button";
import {
  ApiError,
  normalizeTagSerial,
  resolveFinderTag,
  type FinderPublicProfile,
} from "@/lib/api";

export const Route = createFileRoute("/tag/$serial")({
  head: ({ params }) => ({
    meta: [
      { title: `Tag ${params.serial} — Pawgangs finder` },
      { name: "description", content: "Pawgangs NFC pet recovery profile." },
    ],
  }),
  component: TagDirectPage,
});

function TagDirectPage() {
  const { serial } = Route.useParams();
  const normalized = normalizeTagSerial(serial);
  const [status, setStatus] = useState<"loading" | "found" | "error">("loading");
  const [profile, setProfile] = useState<FinderPublicProfile | null>(null);
  const [errorMsg, setErrorMsg] = useState<string>("");

  useEffect(() => {
    let active = true;
    setStatus("loading");
    resolveFinderTag(normalized)
      .then((res) => {
        if (!active) return;
        if (res.valid) {
          setProfile(res);
          setStatus("found");
        } else {
          setErrorMsg(res.message || "This tag is not currently assigned to an active pet.");
          setStatus("error");
        }
      })
      .catch((err: unknown) => {
        if (!active) return;
        if (err instanceof ApiError && err.status === 429) {
          setErrorMsg("Too many tag lookup requests. Please wait a minute and try again.");
        } else if (err instanceof ApiError) {
          setErrorMsg(err.message || "Unable to resolve this tag.");
        } else {
          setErrorMsg("Network error while loading this tag.");
        }
        setStatus("error");
      });

    return () => {
      active = false;
    };
  }, [normalized]);

  return (
    <SiteLayout>
      <section className="bg-hero -mt-[72px] rounded-b-[2.75rem] pt-[72px]">
        <div className="container-site pb-12 pt-10 text-center">
          <span className="inline-flex items-center gap-2 rounded-full border border-border bg-card/70 px-3.5 py-1.5 text-[13px] font-medium text-ink">
            <HeartHandshake className="size-3.5 text-coral" /> Pawgangs NFC tag
          </span>
          <h1 className="display-lg mt-5">
            {status === "found" && profile?.pet_name
              ? `Found ${profile.pet_name}? Thank you.`
              : `Tag ${normalized || serial}`}
          </h1>
        </div>
      </section>

      <section className="container-site py-12 lg:py-16">
        {status === "loading" ? (
          <div className="mx-auto flex min-h-[480px] max-w-2xl flex-col items-center justify-center rounded-3xl border border-border bg-card p-12 text-center">
            <Loader2 className="size-8 animate-spin text-primary" />
            <p className="mt-4 font-medium text-foreground">Loading pet recovery profile...</p>
          </div>
        ) : status === "found" && profile ? (
          <FinderRecoveryView profile={profile} />
        ) : (
          <div className="mx-auto max-w-2xl rounded-[2rem] border border-border bg-card p-10 text-center shadow-soft">
            <span className="mx-auto grid size-16 place-items-center rounded-full bg-danger-soft text-danger">
              <AlertCircle className="size-7" />
            </span>
            <h2 className="mt-6 text-3xl font-bold">Tag unavailable</h2>
            <p className="mx-auto mt-3 max-w-md text-muted-foreground">{errorMsg}</p>
            <div className="mt-8 flex flex-wrap justify-center gap-3">
              <Button asChild size="lg">
                <Link to="/find">Enter another collar ID</Link>
              </Button>
              <Button asChild size="lg" variant="soft">
                <Link to="/sign-in">Owner sign in</Link>
              </Button>
            </div>
          </div>
        )}
      </section>
    </SiteLayout>
  );
}
