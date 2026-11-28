"use client";

// Public live demo of the pterygium models: no sign-in, nothing stored.
// Held-out images are drawn at random from an audited sample of the test fold and analysed live;
// the ground truth is revealed only after the model has answered.

import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, Loader2, RefreshCw, Shuffle, Smartphone, Upload } from "lucide-react";
import { CameraCapture } from "@/components/asha/camera-capture";

// On a phone opened via the laptop's LAN address, "localhost" would be the phone itself: use the page's own host.
const API_URL =
  process.env.NEXT_PUBLIC_API_URL ||
  (typeof window !== "undefined" ? `${window.location.protocol}//${window.location.hostname}:8000` : "http://localhost:8000");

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
  model?: { test_auc?: number; domain_note?: string };
  elapsed_ms?: number;
  timings_ms?: { quality_check: number; models_and_heatmap: number; overlays: number };
};
type TestItem = { id: string; label: string; slid_file: string };
type TestSet = { counts: Record<string, number>; test_fold_size: number; seed: number; split: string; audit: Record<string, boolean | number>; items: TestItem[] };
type Truth = { label: string; slid_file: string };
type Perf = {
  classifier: { auc: number | null; auc_ci95: number[] | null; sensitivity: number | null; specificity: number | null; ppv: number | null; threshold: number | null; test_pterygium: number | null; test_images: number | null };
  segmenter: { iou: Record<string, number> | null; grade_within_one: number | null; mm_mae: number | null };
  latency: { n: number; median_ms: number; p95_ms: number; max_ms: number } | null;
  runtime: { device: string };
};
type Batch = {
  ok: boolean; error?: string; n: number; threshold: number;
  confusion: { tp: number; fn: number; fp: number; tn: number };
  sensitivity: number | null; specificity: number | null; ppv: number | null;
  pinguecula_flagged: number; pinguecula_total: number; ms_per_image: number; total_s: number;
  errors: { id: string; label: string; p: number }[];
};

type Mode = "heldout" | "upload" | "camera";
const LABEL_CLASS = "text-[11px] font-medium tracking-[0.22em] uppercase text-[#6E6057]";
const BTN = "inline-flex items-center gap-2 border border-[#2C2420] px-5 py-2.5 text-[12px] tracking-[0.08em] uppercase text-[#2C2420] transition-all duration-300 hover:bg-[#2C2420] hover:text-[#FAF8F5] disabled:opacity-50 disabled:hover:bg-transparent disabled:hover:text-[#2C2420]";
const pct = (v: number | null | undefined, d = 1) => (v == null ? "-" : `${(v * 100).toFixed(d)}%`);
const TONE: Record<Verdict["code"], { text: string; bar: string; bg: string }> = {
  pterygium: { text: "text-[#8C3B2E]", bar: "bg-[#8C3B2E]", bg: "bg-[#F6ECE8] border-[#E3C9C0]" },
  possible: { text: "text-[#8A6A1F]", bar: "bg-[#8A6A1F]", bg: "bg-[#F7F1E1] border-[#E6D8B0]" },
  none: { text: "text-[#3F6B4F]", bar: "bg-[#3F6B4F]", bg: "bg-[#EDF3EE] border-[#CFE0D3]" },
};

export default function DemoPage() {
  const [mode, setMode] = useState<Mode>("heldout");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [source, setSource] = useState("");
  const [truth, setTruth] = useState<Truth | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [health, setHealth] = useState<"checking" | "ok" | "down">("checking");
  const [testset, setTestset] = useState<TestSet | null>(null);
  const [perf, setPerf] = useState<Perf | null>(null);
  const [batch, setBatch] = useState<Batch | null>(null);
  const [batchBusy, setBatchBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const phoneRef = useRef<HTMLInputElement>(null);
  const seen = useRef<Set<string>>(new Set());

  useEffect(() => {
    fetch(`${API_URL}/api/demo/health`).then((r) => r.json()).then((h) => setHealth(h.models_loaded ? "ok" : "down")).catch(() => setHealth("down"));
    fetch(`${API_URL}/api/demo/testset`).then((r) => r.json()).then((t) => setTestset(t as TestSet)).catch(() => undefined);
  }, []);
  useEffect(() => {
    fetch(`${API_URL}/api/demo/performance`).then((r) => r.json()).then((p) => setPerf(p as Perf)).catch(() => undefined);
  }, [result]);

  const analyze = useCallback(async (file: File | Blob, label: string, known: Truth | null) => {
    setBusy(true);
    setResult(null);
    setTruth(null);
    setSource(label);
    try {
      const body = new FormData();
      body.append("image", file, file instanceof File ? file.name : "heldout.jpg");
      const res = await fetch(`${API_URL}/api/demo/analyze`, { method: "POST", body });
      setResult((await res.json()) as Result);
      setTruth(known); // ground truth is revealed only now, after the model has answered
    } catch {
      setResult({ ok: false, error: "Cannot reach the demo server. Is the backend running on port 8000?" });
    } finally {
      setBusy(false);
    }
  }, []);

  const drawHeldOut = async (cls: "any" | "pterygium" | "pinguecula" | "other") => {
    if (!testset) return;
    let pool = testset.items.filter((i) => cls === "any" || i.label === cls);
    const fresh = pool.filter((i) => !seen.current.has(i.id));
    if (fresh.length) pool = fresh;
    else seen.current.clear();
    const pick = pool[Math.floor(Math.random() * pool.length)];
    seen.current.add(pick.id);
    const blob = await (await fetch(`${API_URL}/api/demo/testset/image/${pick.id}`)).blob();
    await analyze(blob, `Held-out test image ${pick.id.replace("slid_", "#")}`, { label: pick.label, slid_file: pick.slid_file });
  };

  const runBatch = async () => {
    setBatchBusy(true);
    setBatch(null);
    try {
      setBatch((await (await fetch(`${API_URL}/api/demo/testset/evaluate`, { method: "POST" })).json()) as Batch);
    } catch {
      setBatch({ ok: false, error: "Cannot reach the demo server.", n: 0, threshold: 0, confusion: { tp: 0, fn: 0, fp: 0, tn: 0 }, sensitivity: null, specificity: null, ppv: null, pinguecula_flagged: 0, pinguecula_total: 0, ms_per_image: 0, total_s: 0, errors: [] });
    } finally {
      setBatchBusy(false);
    }
  };

  return (
    <div className="bg-[#FAF8F5] text-[#2C2420]">
      {/* Header */}
      <section className="mx-auto max-w-7xl px-6 pb-10 pt-32 md:px-8 md:pt-40">
        <div className="flex items-center gap-3">
          <span className="h-px w-8 bg-[#6E6057]" />
          <p className={LABEL_CLASS}>Live demonstration</p>
        </div>
        <h1 className="mt-6 font-serif text-[clamp(2.2rem,4.2vw,3.8rem)] font-medium leading-[1.05] tracking-[-0.01em] text-[#1F1916]">
          One photo in.
          <br />
          <em className="italic text-[#5E5149]">A graded, explained result out.</em>
        </h1>
        <div className="mt-8 h-px max-w-md bg-[#D4C9BB]" />
        <p className="mt-6 max-w-xl text-[15px] font-medium leading-[1.75] text-[#5E5149]">
          Test the same models the ASHA app uses: on a random image from the held-out test set, on a photo you upload, or live from a camera.
          Nothing is stored.
        </p>
        {health === "down" && (
          <p className="mt-5 border border-[#E3C9C0] bg-[#F6ECE8] px-4 py-3 text-sm text-[#8C3B2E]">
            The demo server is not reachable at {API_URL}. Start the backend (see DEMO.md) and refresh.
          </p>
        )}
      </section>

      {/* Step 1 + result */}
      <section className="mx-auto max-w-7xl px-6 pb-16 md:px-8">
        <div className="grid gap-8 lg:grid-cols-[minmax(0,380px)_minmax(0,1fr)]">
          <aside className="border border-[#E8E2D9] bg-white/50 p-6">
            <p className={LABEL_CLASS}>1 &nbsp; Choose a photo</p>
            <div className="mt-5 flex gap-6 border-b border-[#E8E2D9]">
              {([["heldout", "Held-out test"], ["upload", "Upload"], ["camera", "Live camera"]] as [Mode, string][]).map(([m, t]) => (
                <button
                  key={m}
                  onClick={() => setMode(m)}
                  className={`-mb-px border-b pb-3 text-[12px] uppercase tracking-[0.08em] transition-colors ${mode === m ? "border-[#2C2420] text-[#2C2420]" : "border-transparent text-[#8C7B70] hover:text-[#2C2420]"}`}
                >
                  {t}
                </button>
              ))}
            </div>

            {mode === "heldout" && (
              <div className="mt-6">
                <p className="text-[13px] leading-relaxed text-[#5E5149]">
                  Draws a random image from {testset ? testset.items.length : "..."} photos that were <strong>never used for training or tuning</strong>. The true label
                  stays hidden until the model has answered.
                </p>
                <div className="mt-5 grid grid-cols-2 gap-3">
                  {([["any", "Any"], ["pterygium", "Pterygium"], ["pinguecula", "Pinguecula"], ["other", "Other eye"]] as const).map(([k, t]) => (
                    <button key={k} onClick={() => drawHeldOut(k)} disabled={busy || !testset} className={BTN + " justify-center"}>
                      <Shuffle className="size-3.5" /> {t}
                    </button>
                  ))}
                </div>
                {testset && (
                  <p className="mt-4 text-[11px] leading-relaxed text-[#8C7B70]">
                    Pool: {testset.counts.pterygium} pterygium, {testset.counts.pinguecula} pinguecula, {testset.counts.other} other, a stratified sample of the {testset.test_fold_size}-image test fold.
                  </p>
                )}
              </div>
            )}

            {mode === "upload" && (
              <div className="mt-6">
                <p className="text-[13px] leading-relaxed text-[#5E5149]">Upload a JPG or PNG of a single eye, filling the frame, in even light.</p>
                <button onClick={() => fileRef.current?.click()} className={BTN + " mt-5"}>
                  <Upload className="size-3.5" /> Choose a photo
                </button>
                <input
                  ref={fileRef}
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) analyze(f, `Uploaded: ${f.name}`, null);
                    e.target.value = "";
                  }}
                />
              </div>
            )}

            {mode === "camera" && (
              <div className="mt-6">
                <p className="text-[13px] leading-relaxed text-[#5E5149]">
                  One open eye filling the frame, looking straight ahead, in even light. Hold still until it is sharp.
                </p>
                <div className="mt-5 flex flex-col items-start gap-3">
                  <button onClick={() => phoneRef.current?.click()} className={BTN}>
                    <Smartphone className="size-3.5" /> Take photo with phone camera
                  </button>
                  <button onClick={() => setCameraOpen(true)} className={BTN}>
                    <Camera className="size-3.5" /> Use webcam or iPhone as camera
                  </button>
                </div>
                <input
                  ref={phoneRef}
                  type="file"
                  accept="image/*"
                  capture="environment"
                  className="sr-only"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) analyze(f, "Phone camera photo", null);
                    e.target.value = "";
                  }}
                />
                <p className="mt-4 text-[11px] leading-relaxed text-[#8C7B70]">
                  On a phone, the first button opens the rear camera directly. On a Mac, a nearby iPhone appears in the camera list of the second button
                  (Continuity Camera). The live-camera view needs http://localhost or HTTPS; the phone-camera button works anywhere.
                </p>
              </div>
            )}
          </aside>

          <div className="border border-[#E8E2D9] bg-white/50 p-6">
            <div className="flex items-center justify-between gap-4">
              <p className={LABEL_CLASS}>2 &nbsp; Result</p>
              {source && <span className="truncate text-[12px] text-[#8C7B70]">{source}</span>}
            </div>
            {busy && (
              <div className="flex items-center gap-3 py-24 text-[13px] text-[#6E6057]">
                <Loader2 className="size-4 animate-spin" /> Checking photo quality, detecting, outlining, measuring...
              </div>
            )}
            {!busy && !result && <p className="py-24 text-center font-serif text-xl italic text-[#8C7B70]">Choose a photo to see the result.</p>}
            {!busy && result && !result.ok && <p className="mt-6 border border-[#E3C9C0] bg-[#F6ECE8] px-4 py-3 text-sm text-[#8C3B2E]">{result.error}</p>}
            {!busy && result?.ok && <ResultView r={result} truth={truth} onRetake={() => setCameraOpen(true)} />}
          </div>
        </div>
      </section>

      {/* Held-out check */}
      <section className="border-t border-[#E8E2D9]">
        <div className="mx-auto max-w-7xl px-6 py-16 md:px-8">
          <p className={LABEL_CLASS}>Verify it yourself</p>
          <h2 className="mt-4 font-serif text-3xl font-medium text-[#1F1916] md:text-4xl">Run the models on the whole held-out set.</h2>
          <p className="mt-4 max-w-2xl text-[15px] leading-[1.75] text-[#5E5149]">
            Nothing here is pre-computed. This runs the detector live on every image in the held-out sample and compares each answer with the true label.
          </p>
          <button onClick={runBatch} disabled={batchBusy || !testset} className={BTN + " mt-6"}>
            {batchBusy ? <Loader2 className="size-3.5 animate-spin" /> : <RefreshCw className="size-3.5" />} Run on {testset?.items.length ?? "..."} held-out images
          </button>
          {batch && (batch.ok ? <BatchView b={batch} /> : <p className="mt-6 text-sm text-[#8C3B2E]">{batch.error}</p>)}
        </div>
      </section>

      {/* Performance */}
      {perf && (
        <section className="border-t border-[#E8E2D9] bg-white/40">
          <div className="mx-auto max-w-7xl px-6 py-16 md:px-8">
            <p className={LABEL_CLASS}>Model performance</p>
            <h2 className="mt-4 font-serif text-3xl font-medium text-[#1F1916] md:text-4xl">Measured on the full test fold.</h2>
            <p className="mt-4 max-w-2xl text-[15px] leading-[1.75] text-[#5E5149]">
              {perf.classifier.test_images} images, {perf.classifier.test_pterygium} with pterygium, none seen in training. The detection threshold was chosen on a separate validation fold.
            </p>
            <div className="mt-8 grid grid-cols-2 gap-px border border-[#E8E2D9] bg-[#E8E2D9] md:grid-cols-4">
              <Metric label={`Detection AUC (95% CI ${perf.classifier.auc_ci95?.map((x) => x.toFixed(2)).join("-") ?? "-"})`} value={perf.classifier.auc != null ? perf.classifier.auc.toFixed(3) : "-"} />
              <Metric label={`Sensitivity at threshold ${perf.classifier.threshold}`} value={pct(perf.classifier.sensitivity)} />
              <Metric label="Specificity" value={pct(perf.classifier.specificity)} />
              <Metric label="Precision (PPV)" value={pct(perf.classifier.ppv)} />
              <Metric label="Outline overlap, growth (IoU)" value={perf.segmenter.iou?.pterygium != null ? perf.segmenter.iou.pterygium.toFixed(2) : "-"} />
              <Metric label="Outline overlap, cornea / pupil" value={perf.segmenter.iou ? `${perf.segmenter.iou.cornea.toFixed(2)} / ${perf.segmenter.iou.pupil.toFixed(2)}` : "-"} />
              <Metric label="Grade within one level" value={pct(perf.segmenter.grade_within_one, 0)} />
              <Metric label="Mean error of the mm estimate" value={perf.segmenter.mm_mae != null ? `${perf.segmenter.mm_mae} mm` : "-"} />
            </div>
            <div className="mt-10">
              <p className={LABEL_CLASS}>Inference time on this server ({perf.runtime.device})</p>
              {perf.latency ? (
                <div className="mt-4 grid max-w-2xl grid-cols-3 gap-px border border-[#E8E2D9] bg-[#E8E2D9]">
                  <Metric label={`Median (n=${perf.latency.n})`} value={`${perf.latency.median_ms} ms`} />
                  <Metric label="95th percentile" value={`${perf.latency.p95_ms} ms`} />
                  <Metric label="Slowest" value={`${perf.latency.max_ms} ms`} />
                </div>
              ) : (
                <p className="mt-3 text-[13px] text-[#8C7B70]">Analyse an image to measure.</p>
              )}
              {result?.timings_ms && (
                <p className="mt-3 max-w-2xl text-[12px] leading-relaxed text-[#8C7B70]">
                  Last image: quality check {result.timings_ms.quality_check} ms, detect + outline + heat-map {result.timings_ms.models_and_heatmap} ms, drawing {result.timings_ms.overlays} ms.
                  Most of the time is the heat-map (49 extra detector runs); the verdict alone takes a fraction of that.
                </p>
              )}
            </div>
          </div>
        </section>
      )}

      {/* Provenance and limits */}
      <section className="border-t border-[#E8E2D9]">
        <div className="mx-auto grid max-w-7xl gap-10 px-6 py-16 md:grid-cols-2 md:px-8">
          <div>
            <p className={LABEL_CLASS}>How &quot;held out&quot; is enforced</p>
            <ul className="mt-5 space-y-3 text-[14px] leading-[1.7] text-[#5E5149]">
              <li>The SLID dataset is split into 5 folds. Near-duplicate photos are grouped so they can never straddle two folds.</li>
              <li>Fold 0 is the test fold. Fold 1 picks the training epoch and the detection threshold. Folds 2 to 4 train the models.</li>
              <li>
                The demo pool is a seeded random sample of fold 0 only.{" "}
                {testset && testset.audit.disjoint_from_train_val_ids ? `A script checks it against ${testset.audit.checked_against_images} train/validation images: no shared IDs and no identical files.` : ""}
              </li>
              <li>True labels are the dataset annotations. They are shown only after the model has answered.</li>
            </ul>
          </div>
          <div>
            <p className={LABEL_CLASS}>Limits to keep in mind</p>
            <ul className="mt-5 space-y-3 text-[14px] leading-[1.7] text-[#5E5149]">
              <li>Trained on slit-lamp photographs. Phone and webcam photos are a different domain and are not yet validated.</li>
              <li>The growth outline is scored against AI-assisted reference masks, not a clinician&apos;s hand drawing.</li>
              <li>The test fold has {perf?.classifier.test_pterygium ?? 32} pterygium cases, so every figure carries wide uncertainty.</li>
              <li>A screening aid for referral, not a diagnosis.</li>
            </ul>
          </div>
        </div>
      </section>

      {cameraOpen && (
        <CameraCapture
          eye="right"
          onClose={() => setCameraOpen(false)}
          onCapture={(file) => {
            setCameraOpen(false);
            analyze(file, "Live camera capture", null);
          }}
        />
      )}
    </div>
  );
}

function ResultView({ r, truth, onRetake }: { r: Result; truth: Truth | null; onRetake: () => void }) {
  const v = r.verdict;
  const issues = r.quality?.issues ?? [];
  const p = r.pterygium_probability ?? 0;
  const correct = truth && v ? (truth.label === "pterygium") === (v.code !== "none") : null;
  return (
    <div className="mt-6 space-y-6">
      {r.retake || !v ? (
        <div className="border border-[#E6D8B0] bg-[#F7F1E1] p-5">
          <p className="font-serif text-2xl text-[#8A6A1F]">Please retake the photo</p>
          <ul className="mt-3 list-disc pl-5 text-sm text-[#5E5149]">
            {issues.filter((i) => i.level === "fail").map((i) => <li key={i.check}>{i.message}</li>)}
          </ul>
          <button onClick={onRetake} className={BTN + " mt-4"}><Camera className="size-3.5" /> Open camera</button>
        </div>
      ) : (
        <div className={`border p-5 ${TONE[v.code].bg}`}>
          <div className="flex flex-wrap items-end justify-between gap-3">
            <div>
              <p className={LABEL_CLASS}>Verdict</p>
              <p className={`mt-1 font-serif text-3xl font-medium ${TONE[v.code].text}`}>{v.label}</p>
            </div>
            <div className="text-right">
              <p className={`font-serif text-5xl font-medium leading-none ${TONE[v.code].text}`}>{Math.min(99, Math.round(v.confidence * 100))}%</p>
              <p className="mt-1 text-[11px] uppercase tracking-[0.18em] text-[#6E6057]">confidence</p>
            </div>
          </div>
          <div className="mt-4 h-px w-full bg-[#D4C9BB]"><div className={`h-px ${TONE[v.code].bar}`} style={{ width: `${Math.min(99, Math.round(v.confidence * 100))}%`, height: 3, marginTop: -1 }} /></div>
          <p className="mt-3 text-[13px] text-[#5E5149]">{v.note}</p>
        </div>
      )}

      {truth && v && (
        <div className="flex items-center justify-between gap-4 border border-[#E8E2D9] px-5 py-3 text-[13px]">
          <span className="text-[#5E5149]">
            Ground truth (dataset annotation, file {truth.slid_file}): <strong className="text-[#1F1916]">{truth.label}</strong>
          </span>
          <span className={`text-[11px] font-medium uppercase tracking-[0.18em] ${correct ? "text-[#3F6B4F]" : "text-[#8C3B2E]"}`}>{correct ? "Model correct" : "Model wrong"}</span>
        </div>
      )}

      {r.grading && (
        <div className="grid grid-cols-3 gap-px border border-[#E8E2D9] bg-[#E8E2D9]">
          <Metric label="Grade" value={r.grading.grade ? `${r.grading.grade} of 3` : "-"} />
          <Metric label="Growth onto cornea" value={r.grading.encroachment_mm != null ? `${r.grading.encroachment_mm} mm` : "-"} />
          <Metric label={`Refer (over ${r.grading.referable_mm} mm)`} value={r.grading.refer ? "Yes" : "No"} />
        </div>
      )}

      {r.images && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Panel src={r.images.photo} title="Photo" />
          <Panel src={r.images.segmentation} title="Outline (red = growth)" />
          <Panel src={r.images.heatmap} title="Why (red = decisive area)" />
        </div>
      )}

      {issues.filter((i) => i.level !== "fail").length > 0 && (
        <ul className="space-y-1 text-[12px] text-[#8C7B70]">
          {issues.filter((i) => i.level !== "fail").map((i) => <li key={i.check}>{i.message}</li>)}
        </ul>
      )}

      <p className="border-t border-[#E8E2D9] pt-4 text-[12px] leading-relaxed text-[#8C7B70]">
        P(pterygium) {(p * 100).toFixed(1)}%, flagged for review at {((r.flag_threshold ?? 0) * 100).toFixed(0)}% or above
        {r.probabilities ? ` | other ${Math.round((r.probabilities.other ?? 0) * 100)}%, pinguecula ${Math.round((r.probabilities.pinguecula ?? 0) * 100)}%` : ""}
        {r.elapsed_ms != null ? ` | ${r.elapsed_ms} ms` : ""}. Screening aid, not a diagnosis.
      </p>
    </div>
  );
}

function BatchView({ b }: { b: Batch }) {
  const c = b.confusion;
  return (
    <div className="mt-8 space-y-6">
      <div className="grid grid-cols-2 gap-px border border-[#E8E2D9] bg-[#E8E2D9] md:grid-cols-4">
        <Metric label={`Pterygium caught (${c.tp} of ${c.tp + c.fn})`} value={pct(b.sensitivity)} />
        <Metric label={`Non-pterygium cleared (${c.tn} of ${c.tn + c.fp})`} value={pct(b.specificity)} />
        <Metric label="Pinguecula wrongly flagged" value={`${b.pinguecula_flagged} of ${b.pinguecula_total}`} />
        <Metric label={`Detector time per image (${b.total_s} s total)`} value={`${b.ms_per_image} ms`} />
      </div>
      <div className="grid max-w-md grid-cols-[auto_1fr_1fr] border border-[#E8E2D9] text-center text-[13px]">
        <div className="p-2" />
        <div className="border-l border-[#E8E2D9] p-2 text-[11px] uppercase tracking-[0.12em] text-[#6E6057]">Flagged</div>
        <div className="border-l border-[#E8E2D9] p-2 text-[11px] uppercase tracking-[0.12em] text-[#6E6057]">Not flagged</div>
        <div className="border-t border-[#E8E2D9] p-2 text-left text-[11px] uppercase tracking-[0.12em] text-[#6E6057]">Pterygium</div>
        <div className="border-l border-t border-[#E8E2D9] p-2 font-serif text-xl">{c.tp}</div>
        <div className="border-l border-t border-[#E8E2D9] p-2 font-serif text-xl text-[#8C3B2E]">{c.fn}</div>
        <div className="border-t border-[#E8E2D9] p-2 text-left text-[11px] uppercase tracking-[0.12em] text-[#6E6057]">Not pterygium</div>
        <div className="border-l border-t border-[#E8E2D9] p-2 font-serif text-xl text-[#8A6A1F]">{c.fp}</div>
        <div className="border-l border-t border-[#E8E2D9] p-2 font-serif text-xl">{c.tn}</div>
      </div>
      <p className="max-w-2xl text-[12px] leading-relaxed text-[#8C7B70]">
        This sample is enriched with pterygium (27% against 6% in the full test fold), so its precision ({pct(b.ppv, 0)}) reads higher than the full-fold figure above. Sensitivity
        and specificity do not depend on that mix. Detector only: no outline or heat-map, which is why it is fast.
      </p>
      {b.errors.length > 0 && (
        <div>
          <p className={LABEL_CLASS}>Where it is wrong ({b.errors.length})</p>
          <ul className="mt-3 divide-y divide-[#E8E2D9] border border-[#E8E2D9] text-[13px]">
            {b.errors.map((e) => (
              <li key={e.id} className="flex items-center justify-between px-4 py-2">
                <span>{e.id.replace("slid_", "#")} <span className="text-[#8C7B70]">is {e.label}</span></span>
                <span className="text-[#5E5149]">{e.label === "pterygium" ? "missed" : "false alarm"}, P = {(e.p * 100).toFixed(0)}%</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-[#FAF8F5] px-4 py-5">
      <p className="font-serif text-3xl font-medium leading-none text-[#1F1916]">{value}</p>
      <p className="mt-2 text-[11px] leading-snug tracking-[0.04em] text-[#8C7B70]">{label}</p>
    </div>
  );
}

function Panel({ src, title }: { src: string | null; title: string }) {
  return (
    <figure>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={title} className="aspect-[4/3] w-full border border-[#E8E2D9] object-contain bg-[#F2EEE8]" />
      ) : (
        <div className="grid aspect-[4/3] place-items-center border border-[#E8E2D9] text-xs text-[#8C7B70]">not available</div>
      )}
      <figcaption className="mt-2 text-[11px] uppercase tracking-[0.12em] text-[#6E6057]">{title}</figcaption>
    </figure>
  );
}
