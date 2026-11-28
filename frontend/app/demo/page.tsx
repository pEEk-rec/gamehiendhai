"use client";

// Public live demo of the pterygium image models: no sign-in, nothing stored.
// Three ways in: held-out sample photos, upload a photo, or capture live from a camera.

import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, Camera, CheckCircle2, Loader2, RefreshCw, ScanEye, Upload } from "lucide-react";
import { CameraCapture } from "@/components/asha/camera-capture";
import { cn } from "@/lib/utils";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

type Verdict = { code: "pterygium" | "possible" | "none"; label: string; confidence: number; note: string };
type Grading = { grade: number | null; encroachment_mm: number | null; fraction_to_pupil: number | null; side: string | null; refer: boolean; referable_mm: number };
type Issue = { check: string; level: "fail" | "warn" | "info"; message: string };
type Result = {
  ok: boolean;
  error?: string;
  retake?: boolean;
  quality?: { status: string; issues: Issue[] };
  verdict?: Verdict | null;
  pterygium_probability?: number;
  flag_threshold?: number;
  probabilities?: Record<string, number>;
  grading?: Grading | null;
  images?: { photo: string | null; segmentation: string | null; heatmap: string | null };
  model?: { test_auc?: number; segmenter_iou?: Record<string, number>; domain_note?: string };
  elapsed_ms?: number;
  timings_ms?: { quality_check: number; models_and_heatmap: number; overlays: number };
};

type Perf = {
  classifier: { auc: number | null; auc_ci95: number[] | null; sensitivity: number | null; specificity: number | null; ppv: number | null; threshold: number | null; test_pterygium: number | null; test_images: number | null };
  segmenter: { iou: Record<string, number> | null; grade_within_one: number | null; mm_mae: number | null; test_images: number | null };
  latency: { n: number; median_ms: number; p95_ms: number; max_ms: number } | null;
  runtime: { device: string; cpu: string; python: string };
};

const SAMPLES = [
  { file: "pterygium-advanced.jpg", title: "Advanced pterygium", truth: "Pterygium" },
  { file: "pterygium-large.jpg", title: "Large pterygium", truth: "Pterygium" },
  { file: "pterygium-grade3.jpg", title: "Pterygium reaching pupil", truth: "Pterygium" },
  { file: "pterygium-early.jpg", title: "Early pterygium", truth: "Pterygium" },
  { file: "pinguecula.jpg", title: "Pinguecula (look-alike)", truth: "Not pterygium" },
  { file: "healthy-eye.jpg", title: "Healthy eye", truth: "Not pterygium" },
  { file: "hard-case-missed.jpg", title: "Hard case (model misses it)", truth: "Pterygium" },
];

const TONE: Record<Verdict["code"], string> = {
  pterygium: "border-destructive/40 bg-destructive/10 text-destructive",
  possible: "border-warning/40 bg-warning/10 text-warning",
  none: "border-success/40 bg-success/10 text-success",
};

export default function DemoPage() {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [source, setSource] = useState<string>("");
  const [cameraOpen, setCameraOpen] = useState(false);
  const [health, setHealth] = useState<"checking" | "ok" | "down">("checking");
  const [perf, setPerf] = useState<Perf | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);

  // Held-out test metrics + measured latency; refreshed after every analysis so the latency stats are live.
  useEffect(() => {
    fetch(`${API_URL}/api/demo/performance`)
      .then((r) => r.json())
      .then((p) => setPerf(p as Perf))
      .catch(() => undefined);
  }, [result]);

  useEffect(() => {
    fetch(`${API_URL}/api/demo/health`)
      .then((r) => r.json())
      .then((h) => setHealth(h.models_loaded ? "ok" : "down"))
      .catch(() => setHealth("down"));
  }, []);

  const analyze = useCallback(async (file: File | Blob, label: string) => {
    setBusy(true);
    setResult(null);
    setSource(label);
    try {
      const body = new FormData();
      body.append("image", file, file instanceof File ? file.name : "sample.jpg");
      const res = await fetch(`${API_URL}/api/demo/analyze`, { method: "POST", body });
      setResult((await res.json()) as Result);
    } catch {
      setResult({ ok: false, error: "Cannot reach the demo server. Is the backend running on port 8000?" });
    } finally {
      setBusy(false);
    }
  }, []);

  const runSample = async (s: (typeof SAMPLES)[number]) => {
    const blob = await (await fetch(`/demo-samples/${s.file}`)).blob();
    await analyze(blob, `Sample: ${s.title}`);
  };

  return (
    <main className="mx-auto max-w-6xl px-4 py-8 sm:px-6">
      <header className="mb-6">
        <div className="flex items-center gap-2 text-sm font-medium text-primary">
          <ScanEye className="size-4" /> CareSync Eye - live demo
        </div>
        <h1 className="mt-1 text-2xl font-semibold sm:text-3xl">Pterygium screening from a single eye photo</h1>
        <p className="mt-1 max-w-2xl text-sm text-muted-foreground">
          Pick a sample, upload a photo, or use the live camera. Nothing is stored. The result comes from the same models and
          measurement the ASHA app uses.
        </p>
        {health === "down" && (
          <p className="mt-3 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">
            The demo server is not reachable at {API_URL}. Start the backend (see DEMO.md) and refresh.
          </p>
        )}
      </header>

      <section className="grid gap-4 lg:grid-cols-[1fr_1.4fr]">
        <div className="space-y-4">
          <div className="rounded-xl border border-border bg-card p-4">
            <h2 className="text-sm font-semibold">1. Your photo</h2>
            <div className="mt-3 grid grid-cols-2 gap-3">
              <button
                onClick={() => setCameraOpen(true)}
                className="flex flex-col items-center gap-2 rounded-lg border border-border px-3 py-4 text-sm font-medium transition hover:border-primary hover:bg-primary/5"
              >
                <Camera className="size-6 text-primary" /> Live camera
              </button>
              <button
                onClick={() => fileRef.current?.click()}
                className="flex flex-col items-center gap-2 rounded-lg border border-border px-3 py-4 text-sm font-medium transition hover:border-primary hover:bg-primary/5"
              >
                <Upload className="size-6 text-primary" /> Upload photo
              </button>
              <input
                ref={fileRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) analyze(f, `Upload: ${f.name}`);
                  e.target.value = "";
                }}
              />
            </div>
            <p className="mt-3 text-xs text-muted-foreground">
              Tip for the camera: one open eye filling the frame, looking straight ahead, in even light. Hold still until sharp.
            </p>
          </div>

          <div className="rounded-xl border border-border bg-card p-4">
            <h2 className="text-sm font-semibold">Or try a test-set sample</h2>
            <p className="mt-0.5 text-xs text-muted-foreground">Held-out images the model never trained on.</p>
            <div className="mt-3 grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-2">
              {SAMPLES.map((s) => (
                <button
                  key={s.file}
                  onClick={() => runSample(s)}
                  disabled={busy}
                  className="group overflow-hidden rounded-lg border border-border text-left transition hover:border-primary disabled:opacity-60"
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={`/demo-samples/${s.file}`} alt={s.title} className="aspect-[4/3] w-full object-cover" />
                  <div className="px-2 py-1.5">
                    <div className="text-xs font-medium leading-tight">{s.title}</div>
                    <div className="text-[11px] text-muted-foreground">Truth: {s.truth}</div>
                  </div>
                </button>
              ))}
            </div>
          </div>
        </div>

        <div className="space-y-4">
          <div className="rounded-xl border border-border bg-card p-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">2. Result</h2>
              {source && <span className="truncate text-xs text-muted-foreground">{source}</span>}
            </div>

            {busy && (
              <div className="mt-6 flex items-center gap-3 py-10 text-sm text-muted-foreground">
                <Loader2 className="size-5 animate-spin" /> Checking photo quality, detecting, outlining, measuring...
              </div>
            )}

            {!busy && !result && <p className="py-14 text-center text-sm text-muted-foreground">Choose a photo to see the verdict here.</p>}

            {!busy && result && !result.ok && (
              <p className="mt-4 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive">{result.error}</p>
            )}

            {!busy && result?.ok && <ResultView r={result} onRetake={() => setCameraOpen(true)} />}
          </div>
          {perf && <PerformanceCard perf={perf} last={result?.ok ? result : null} />}
        </div>
      </section>

      {cameraOpen && (
        <CameraCapture
          eye="right"
          onClose={() => setCameraOpen(false)}
          onCapture={(file) => {
            setCameraOpen(false);
            analyze(file, "Live camera capture");
          }}
        />
      )}
    </main>
  );
}

function ResultView({ r, onRetake }: { r: Result; onRetake: () => void }) {
  const v = r.verdict;
  const issues = r.quality?.issues ?? [];
  const p = r.pterygium_probability ?? 0;
  return (
    <div className="mt-3 space-y-4">
      {r.retake || !v ? (
        <div className="rounded-lg border border-warning/40 bg-warning/10 p-4">
          <div className="flex items-center gap-2 font-semibold text-warning">
            <AlertTriangle className="size-5" /> Please retake the photo
          </div>
          <ul className="mt-2 list-disc pl-5 text-sm">
            {issues.filter((i) => i.level === "fail").map((i) => <li key={i.check}>{i.message}</li>)}
          </ul>
          <button onClick={onRetake} className="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground">
            <RefreshCw className="size-4" /> Open camera
          </button>
        </div>
      ) : (
        <div className={cn("rounded-lg border p-4", TONE[v.code])}>
          <div className="flex flex-wrap items-end justify-between gap-2">
            <div>
              <div className="text-xs font-medium uppercase tracking-wide opacity-80">Verdict</div>
              <div className="text-xl font-semibold">{v.label}</div>
            </div>
            <div className="text-right">
              <div className="text-3xl font-semibold leading-none">{Math.round(v.confidence * 100)}%</div>
              <div className="text-xs opacity-80">confidence</div>
            </div>
          </div>
          <div className="mt-3 h-2 overflow-hidden rounded-full bg-black/10">
            <div className="h-full rounded-full bg-current" style={{ width: `${Math.round(v.confidence * 100)}%` }} />
          </div>
          <p className="mt-2 text-xs opacity-90">{v.note}</p>
        </div>
      )}

      {r.grading && (
        <div className="grid grid-cols-3 gap-3 text-center">
          <Stat label="Grade" value={r.grading.grade ? `${r.grading.grade} of 3` : "-"} />
          <Stat label="Onto cornea" value={r.grading.encroachment_mm != null ? `${r.grading.encroachment_mm} mm` : "-"} />
          <Stat
            label={`Refer (> ${r.grading.referable_mm} mm)`}
            value={r.grading.refer ? "Yes" : "No"}
            tone={r.grading.refer ? "bad" : "good"}
          />
        </div>
      )}

      {r.images && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <Panel src={r.images.photo} title="Photo" />
          <Panel src={r.images.segmentation} title="Outline (red = growth)" />
          <Panel src={r.images.heatmap} title="Why (red = decisive area)" />
        </div>
      )}

      {issues.filter((i) => i.level !== "fail").length > 0 && (
        <ul className="space-y-1 text-xs text-muted-foreground">
          {issues.filter((i) => i.level !== "fail").map((i) => (
            <li key={i.check} className="flex gap-1.5"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" />{i.message}</li>
          ))}
        </ul>
      )}

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-border pt-3 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1"><CheckCircle2 className="size-3.5" /> P(pterygium) {(p * 100).toFixed(1)}%, flag at {((r.flag_threshold ?? 0) * 100).toFixed(0)}%</span>
        {r.probabilities && <span>Other {Math.round((r.probabilities.other ?? 0) * 100)}% | Pinguecula {Math.round((r.probabilities.pinguecula ?? 0) * 100)}%</span>}
        {r.elapsed_ms != null && <span>{r.elapsed_ms} ms</span>}
      </div>
      <p className="text-[11px] leading-relaxed text-muted-foreground">
        Screening aid, not a diagnosis. Test-set AUC {r.model?.test_auc ?? "-"}. {r.model?.domain_note}
      </p>
    </div>
  );
}

const pct = (v: number | null | undefined, d = 1) => (v == null ? "-" : `${(v * 100).toFixed(d)}%`);

function PerformanceCard({ perf, last }: { perf: Perf; last: Result | null }) {
  const c = perf.classifier;
  const s = perf.segmenter;
  const l = perf.latency;
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <h2 className="text-sm font-semibold">Model performance</h2>
      <p className="mt-0.5 text-xs text-muted-foreground">
        Measured on {c.test_images} held-out test images ({c.test_pterygium} with pterygium) the models never trained on.
      </p>
      <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label={`AUC (95% CI ${c.auc_ci95?.map((x) => x.toFixed(2)).join("-") ?? "-"})`} value={c.auc != null ? c.auc.toFixed(3) : "-"} />
        <Stat label={`Sensitivity @ ${c.threshold}`} value={pct(c.sensitivity)} />
        <Stat label="Specificity" value={pct(c.specificity)} />
        <Stat label="Outline IoU (growth)" value={s.iou?.pterygium != null ? s.iou.pterygium.toFixed(2) : "-"} />
      </div>
      <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="Cornea IoU" value={s.iou?.cornea != null ? s.iou.cornea.toFixed(2) : "-"} />
        <Stat label="Pupil IoU" value={s.iou?.pupil != null ? s.iou.pupil.toFixed(2) : "-"} />
        <Stat label="Grade within 1" value={pct(s.grade_within_one, 0)} />
        <Stat label="mm error (mean)" value={s.mm_mae != null ? `${s.mm_mae} mm` : "-"} />
      </div>
      <div className="mt-4 border-t border-border pt-3">
        <div className="text-xs font-medium">Inference time (this server: {perf.runtime.device})</div>
        {l ? (
          <div className="mt-2 grid grid-cols-3 gap-3">
            <Stat label={`Median (n=${l.n})`} value={`${l.median_ms} ms`} />
            <Stat label="95th percentile" value={`${l.p95_ms} ms`} />
            <Stat label="Slowest" value={`${l.max_ms} ms`} />
          </div>
        ) : (
          <p className="mt-1 text-xs text-muted-foreground">Run an analysis to measure.</p>
        )}
        {last?.timings_ms && (
          <p className="mt-2 text-[11px] text-muted-foreground">
            Last image: quality check {last.timings_ms.quality_check} ms, detect + outline + heat-map {last.timings_ms.models_and_heatmap} ms, drawing{" "}
            {last.timings_ms.overlays} ms. Most of the time is the heat-map (49 extra detector runs); the verdict alone is faster.
          </p>
        )}
      </div>
    </div>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: "good" | "bad" }) {
  return (
    <div className="rounded-lg border border-border px-2 py-2.5">
      <div className={cn("text-lg font-semibold", tone === "bad" && "text-destructive", tone === "good" && "text-success")}>{value}</div>
      <div className="text-[11px] text-muted-foreground">{label}</div>
    </div>
  );
}

function Panel({ src, title }: { src: string | null; title: string }) {
  return (
    <figure className="overflow-hidden rounded-lg border border-border bg-black/5">
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={title} className="aspect-[4/3] w-full object-contain" />
      ) : (
        <div className="grid aspect-[4/3] place-items-center text-xs text-muted-foreground">not available</div>
      )}
      <figcaption className="px-2 py-1 text-center text-[11px] text-muted-foreground">{title}</figcaption>
    </figure>
  );
}
