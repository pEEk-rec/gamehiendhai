"use client";

import { useState } from "react";
import { Download, ExternalLink } from "lucide-react";
import { cn } from "@/lib/utils";

// View or download a saved report (an HTML file with the photos embedded).
// The view tab is opened before the request so the browser's popup blocker
// treats it as part of the click.
export async function showReport(load: () => Promise<string>, filename: string, download: boolean) {
  const win = download ? null : window.open("", "_blank");
  try {
    const html = await load();
    const url = URL.createObjectURL(new Blob([html], { type: "text/html" }));
    if (download) {
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      a.click();
    } else if (win) {
      win.location.href = url;
    } else {
      window.location.href = url;
    }
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  } catch (err) {
    win?.close();
    throw err;
  }
}

export function ReportButtons({
  load, filename, onError, className,
}: { load: () => Promise<string>; filename: string; onError: (message: string) => void; className?: string }) {
  const [busy, setBusy] = useState<"view" | "download" | null>(null);
  const run = async (mode: "view" | "download") => {
    setBusy(mode);
    try {
      await showReport(load, filename, mode === "download");
    } catch (err) {
      onError(err instanceof Error ? err.message : "Could not load the report");
    } finally {
      setBusy(null);
    }
  };
  const btn = "inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-2 text-sm disabled:opacity-60";
  return (
    <div className={cn("flex flex-wrap gap-2", className)}>
      <button type="button" onClick={() => run("view")} disabled={!!busy} className={btn}>
        <ExternalLink className="size-4" />{busy === "view" ? "Opening..." : "View report"}
      </button>
      <button type="button" onClick={() => run("download")} disabled={!!busy} className={btn}>
        <Download className="size-4" />{busy === "download" ? "Preparing..." : "Download"}
      </button>
    </div>
  );
}

export function reportFilename(...parts: (string | null | undefined)[]) {
  const slug = parts.filter(Boolean).join("-").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return `${slug || "report"}.html`;
}
