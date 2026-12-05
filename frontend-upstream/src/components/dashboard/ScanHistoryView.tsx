import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  Eye,
  History,
  Loader2,
  MapPin,
  PencilLine,
  RefreshCw,
} from "lucide-react";

import { ScanHistoryMap } from "@/components/maps/ScanHistoryMap";
import { Button } from "@/components/ui/button";
import { ApiError, listOwnerScans, type OwnerScanEvent } from "@/lib/api";
import { DEMO_BANNER_TEXT, DEMO_SCAN_EVENTS } from "@/lib/demo-scans";

export function ScanHistoryView({
  initialScans,
  apiKeyOverride,
  leafletLoaderOverride,
}: {
  initialScans?: OwnerScanEvent[];
  apiKeyOverride?: string | null | undefined;
  leafletLoaderOverride?: (() => Promise<typeof import("leaflet")>) | undefined;
} = {}) {
  const [scans, setScans] = useState<OwnerScanEvent[]>(initialScans ?? []);
  const [loading, setLoading] = useState(initialScans === undefined);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [selectedScanId, setSelectedScanId] = useState<string | null>(null);
  const [modePreference, setModePreference] = useState<"auto" | "demo" | "live">(
    "auto",
  );

  const loadScans = useCallback(async () => {
    setLoading(true);
    setErrorMsg(null);
    try {
      const data = await listOwnerScans({ limit: 50 });
      setScans(data);
      if (data.length > 0) {
        setModePreference("auto");
      }
    } catch (err) {
      setErrorMsg(
        err instanceof ApiError
          ? err.message
          : "Unable to load scan history right now.",
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (initialScans !== undefined) {
      setScans(initialScans);
      if (initialScans.length > 0) {
        setModePreference("auto");
      }
      return;
    }
    void loadScans();
  }, [initialScans, loadScans]);

  if (loading) {
    return (
      <div className="flex items-center justify-center py-12">
        <Loader2 className="size-5 animate-spin text-primary" />
      </div>
    );
  }

  if (errorMsg) {
    return (
      <div className="rounded-3xl border border-destructive/30 bg-destructive/5 p-8 text-center">
        <AlertCircle className="mx-auto size-10 text-destructive" />
        <h3 className="mt-3 text-lg font-bold">Could not load scan history</h3>
        <p className="mt-1 text-sm text-muted-foreground">{errorMsg}</p>
        <Button onClick={() => void loadScans()} className="mt-5" size="sm">
          <RefreshCw className="size-4" /> Retry
        </Button>
      </div>
    );
  }

  const isDemoActive =
    modePreference === "demo" || (modePreference === "auto" && scans.length === 0);
  const displayedScans: OwnerScanEvent[] = isDemoActive ? DEMO_SCAN_EVENTS : scans;

  function handleModeSwitch(nextMode: "demo" | "live") {
    setModePreference(nextMode);
    setSelectedScanId(null);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <span className="eyebrow">Scan history</span>
          <h2 className="mt-1 text-3xl font-bold">Recent tag scans</h2>
        </div>

        <div
          className="inline-flex items-center rounded-xl border border-border bg-card p-1"
          role="group"
          aria-label="Scan history data mode"
        >
          <button
            type="button"
            data-testid="scan-mode-demo"
            aria-pressed={isDemoActive}
            onClick={() => handleModeSwitch("demo")}
            className={`cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              isDemoActive
                ? "bg-amber-500/15 text-amber-900 dark:text-amber-200"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Demo Mode
          </button>
          <button
            type="button"
            data-testid="scan-mode-live"
            aria-pressed={!isDemoActive}
            onClick={() => handleModeSwitch("live")}
            className={`cursor-pointer rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              !isDemoActive
                ? "bg-primary text-primary-foreground"
                : "text-muted-foreground hover:text-foreground"
            }`}
          >
            Live Mode
          </button>
        </div>
      </div>

      {isDemoActive && (
        <div
          className="rounded-2xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 text-sm"
          data-testid="scan-demo-banner"
        >
          <p className="font-semibold text-amber-900 dark:text-amber-200">
            {DEMO_BANNER_TEXT}
          </p>
          <p className="mt-0.5 text-xs text-amber-900/80 dark:text-amber-200/80">
            Showing illustrative sample scan records around Chennai. These are not actual finder scans and are never stored in your account.
            {scans.length === 0 ? " Switch to Live Mode to view your real scan status." : ""}
          </p>
        </div>
      )}

      <ScanHistoryMap
        scans={displayedScans}
        selectedScanId={selectedScanId}
        onSelectScan={(id) => setSelectedScanId(id)}
        isDemoMode={isDemoActive}
        apiKeyOverride={apiKeyOverride}
        leafletLoaderOverride={leafletLoaderOverride}
      />

      {displayedScans.length === 0 ? (
        <div
          className="rounded-3xl border border-dashed border-border bg-card p-12 text-center"
          data-testid="scan-history-empty"
        >
          <History className="mx-auto size-12 text-muted-foreground" />
          <h3 className="mt-4 text-xl font-bold">No scans yet</h3>
          <p className="mt-2 text-muted-foreground">
            Tag scans will appear here when someone finds your pet.
          </p>
        </div>
      ) : (
        <div className="overflow-hidden rounded-3xl border border-border bg-card">
          <ul className="divide-y divide-border">
            {displayedScans.map((scan) => {
              const isSelected = scan.id === selectedScanId;
              return (
                <li key={scan.id}>
                  <button
                    type="button"
                    data-testid={`scan-row-${scan.id}`}
                    aria-selected={isSelected}
                    onClick={() => setSelectedScanId(scan.id)}
                    className={`flex w-full cursor-pointer items-center gap-4 p-4 text-left transition-colors ${
                      isSelected ? "bg-primary/10" : "hover:bg-muted/50"
                    }`}
                  >
                    <div
                      className={`grid size-11 shrink-0 place-items-center rounded-xl ${getScanTone(scan.location_provenance)}`}
                    >
                      {getScanIcon(scan.location_provenance)}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="truncate font-medium text-foreground">
                        {scan.pet_name} —{" "}
                        {scan.coarse_area || `${scan.pet_name}'s tag scanned`}
                      </p>
                      <p className="text-sm text-muted-foreground">
                        {scan.coarse_area || "Location not shared"}
                      </p>
                    </div>
                    <time className="whitespace-nowrap text-xs text-muted-foreground">
                      {new Date(scan.created_at).toLocaleString()}
                    </time>
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

function getScanTone(provenance: string): string {
  switch (provenance) {
    case "finder_granted":
      return "bg-tile-sky text-ink";
    case "finder_denied":
      return "bg-tile-rose text-coral";
    case "owner_shared":
      return "bg-success-soft text-success";
    default:
      return "bg-secondary text-ink";
  }
}

function getScanIcon(provenance: string) {
  switch (provenance) {
    case "finder_granted":
      return <MapPin className="size-4" />;
    case "finder_denied":
      return <Eye className="size-4" />;
    case "owner_shared":
      return <PencilLine className="size-4" />;
    default:
      return <History className="size-4" />;
  }
}
