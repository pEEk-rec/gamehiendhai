"use client";

// Public live demo: choose a photo (held-out test image, upload, or camera) and get the screening result.
// Nothing is stored. Held-out images come from the backend; the true label is revealed only after the answer.

import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, Loader2, Shuffle, Smartphone, Upload } from "lucide-react";
import { CameraCapture } from "@/components/asha/camera-capture";
import { previewDemoFrame } from "@/services/asha-api";
import { apiBase } from "@/lib/api-base";
import type { DeploymentMode, Symptom, V3Decision } from "@/services/v3";
import { BackendScores, DeploymentNotice, DoctorFeedback, LimbusScanPanel, RetakeCard, ShadowCounter, V3Summary } from "@/components/v3-result";

// On a phone opened via the laptop's address, calls go through this site (see lib/api-base.ts).
const API_URL = apiBase();

type Verdict = { code: "pterygium" | "possible" | "none"; label: string; confidence: number };
// The v3 response (docs/contracts.md); everything shown comes from it.
type Result = Partial<V3Decision> & {
  ok: boolean;
  error?: string;
  verdict?: Verdict | null;
  images?: { photo: string | null; segmentation: string | null; heatmap: string | null };
  elapsed_ms?: number;
};
type TestItem = { id: string; label: string; slid_file: string };
type Truth = { label: string; slid_file: string };
type Mode = "heldout" | "upload" | "camera";

const SYMPTOMS: [Symptom, string][] = [["redness", "Redness"], ["irritation", "Irritation"], ["watering", "Watering"], ["growth_noticed", "Growth noticed"]];

const LABEL = "text-[11px] font-medium tracking-[0.22em] uppercase text-[#6E6057]";
const BTN =
  "inline-flex items-center justify-center gap-2 border border-[#2C2420] px-5 py-2.5 text-[12px] tracking-[0.08em] uppercase text-[#2C2420] transition-all duration-300 hover:bg-[#2C2420] hover:text-[#FAF8F5] disabled:opacity-50 disabled:hover:bg-transparent disabled:hover:text-[#2C2420]";

export default function DemoPage() {
  const [mode, setMode] = useState<Mode>("heldout");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [truth, setTruth] = useState<Truth | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [items, setItems] = useState<TestItem[]>([]);
  const [eyeSide, setEyeSide] = useState<"left" | "right">("right");
  const [symptoms, setSymptoms] = useState<Symptom[]>([]);
  const [uploadKind, setUploadKind] = useState<DeploymentMode>("validated");
  const [feedbackTick, setFeedbackTick] = useState(0);
  const fileRef = useRef<HTMLInputElement>(null);
  const phoneRef = useRef<HTMLInputElement>(null);
  const seen = useRef<Set<string>>(new Set());

  useEffect(() => {
    fetch(`${API_URL}/api/demo/testset`)
      .then((r) => r.json())
      .then((t) => setItems(t.items as TestItem[]))
      .catch(() => undefined);
  }, []);

  // Held-out test images are slit-lamp photos (validated); camera photos are phone photos (assisted); uploads say which.
  const analyze = useCallback(async (file: File | Blob, known: Truth | null, mode: DeploymentMode) => {
    setBusy(true);
    setResult(null);
    setTruth(null);
    try {
      const body = new FormData();
      body.append("image", file, file instanceof File ? file.name : "photo.jpg");
      body.append("mode", mode);
      body.append("eye_side", eyeSide);
      if (symptoms.length) body.append("symptoms", symptoms.join(","));
      const res = await fetch(`${API_URL}/api/demo/analyze`, { method: "POST", body });
      setResult((await res.json()) as Result);
      setTruth(known); // revealed only after the model has answered
    } catch {
      setResult({ ok: false, error: "Cannot reach the demo server. Is the backend running?" });
    } finally {
      setBusy(false);
    }
  }, [eyeSide, symptoms]);

  const draw = async (cls: "any" | "pterygium" | "pinguecula" | "other") => {
    let pool = items.filter((i) => cls === "any" || i.label === cls);
    const fresh = pool.filter((i) => !seen.current.has(i.id));
    if (fresh.length) pool = fresh;
    else seen.current.clear();
    const pick = pool[Math.floor(Math.random() * pool.length)];
    if (!pick) return;
    seen.current.add(pick.id);
    const blob = await (await fetch(`${API_URL}/api/demo/testset/image/${pick.id}`)).blob();
    await analyze(blob, { label: pick.label, slid_file: pick.slid_file }, "validated");
  };

  const tabs: [Mode, string][] = [["heldout", "Test image"], ["upload", "Upload"], ["camera", "Camera"]];

  return (
    <div className="bg-[#FAF8F5] text-[#2C2420]">
      <section className="mx-auto max-w-7xl px-6 pb-8 pt-32 md:px-8 md:pt-40">
        <div className="flex items-center gap-3">
          <span className="h-px w-8 bg-[#6E6057]" />
          <p className={LABEL}>Live demo</p>
        </div>
        <h1 className="mt-6 font-serif text-[clamp(2.2rem,4.2vw,3.8rem)] font-medium leading-[1.05] tracking-[-0.01em] text-[#1F1916]">
          Screen an eye photo.
          <br />
          <em className="italic text-[#5E5149]">See the result in seconds.</em>
        </h1>
      </section>

      <section className="mx-auto max-w-7xl px-6 pb-24 md:px-8">
        <div className="grid gap-8 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
          <aside className="self-start border border-[#E8E2D9] bg-white/50 p-6">
            <div className="flex gap-6 border-b border-[#E8E2D9]">
              {tabs.map(([m, t]) => (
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
              <div className="mt-6 grid grid-cols-2 gap-3">
                {([["any", "Random"], ["pterygium", "Pterygium"], ["pinguecula", "Pinguecula"], ["other", "Other eye"]] as const).map(([k, t]) => (
                  <button key={k} onClick={() => draw(k)} disabled={busy || !items.length} className={BTN}>
                    <Shuffle className="size-3.5" /> {t}
                  </button>
                ))}
              </div>
            )}

            {mode === "upload" && (
              <div className="mt-6 space-y-4">
                <div>
                  <p className={LABEL}>Photo type</p>
                  <div className="mt-2 flex gap-2">
                    {([["validated", "Slit-lamp"], ["assisted", "Phone"]] as const).map(([k, t]) => (
                      <button key={k} onClick={() => setUploadKind(k)} aria-pressed={uploadKind === k}
                        className={`flex-1 border px-3 py-2 text-[12px] uppercase tracking-[0.08em] ${uploadKind === k ? "border-[#2C2420] bg-[#2C2420] text-[#FAF8F5]" : "border-[#E8E2D9] text-[#6E6057]"}`}>
                        {t}
                      </button>
                    ))}
                  </div>
                </div>
                <button onClick={() => fileRef.current?.click()} disabled={busy} className={BTN + " w-full"}>
                  <Upload className="size-3.5" /> Choose a photo
                </button>
                <input
                  ref={fileRef}
                  type="file"
                  accept="image/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) analyze(f, null, uploadKind);
                    e.target.value = "";
                  }}
                />
              </div>
            )}

            {mode === "camera" && (
              <div className="mt-6 flex flex-col gap-3">
                <button onClick={() => setCameraOpen(true)} disabled={busy} className={BTN}>
                  <Camera className="size-3.5" /> Live camera
                </button>
                <button onClick={() => phoneRef.current?.click()} disabled={busy} className={BTN}>
                  <Smartphone className="size-3.5" /> Take photo (on a phone)
                </button>
                <input
                  ref={phoneRef}
                  type="file"
                  accept="image/*"
                  capture="environment"
                  className="sr-only"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) analyze(f, null, "assisted");
                    e.target.value = "";
                  }}
                />
              </div>
            )}

            <div className="mt-6 space-y-4 border-t border-[#E8E2D9] pt-5">
              <div>
                <p className={LABEL}>Eye</p>
                <div className="mt-2 flex gap-2">
                  {(["right", "left"] as const).map((e) => (
                    <button key={e} onClick={() => setEyeSide(e)} aria-pressed={eyeSide === e}
                      className={`flex-1 border px-3 py-2 text-[12px] uppercase tracking-[0.08em] ${eyeSide === e ? "border-[#2C2420] bg-[#2C2420] text-[#FAF8F5]" : "border-[#E8E2D9] text-[#6E6057]"}`}>
                      {e}
                    </button>
                  ))}
                </div>
              </div>
              <fieldset>
                <legend className={LABEL}>Symptoms</legend>
                <div className="mt-2 grid grid-cols-2 gap-2 text-[13px] text-[#5E5149]">
                  {SYMPTOMS.map(([k, t]) => (
                    <label key={k} className="flex items-center gap-2">
                      <input type="checkbox" checked={symptoms.includes(k)} className="accent-[#2C2420]"
                        onChange={(e) => setSymptoms((cur) => (e.target.checked ? [...cur, k] : cur.filter((x) => x !== k)))} />
                      {t}
                    </label>
                  ))}
                </div>
              </fieldset>
            </div>

            <div className="mt-6 border-t border-[#E8E2D9] pt-5">
              <p className={LABEL}>Phone AI vs doctors (live)</p>
              <div className="mt-3"><ShadowCounter refresh={feedbackTick} /></div>
            </div>
          </aside>

          <div className="min-h-[420px] border border-[#E8E2D9] bg-white/50 p-6">
            {busy && (
              <div className="flex items-center gap-3 py-24 text-[13px] text-[#6E6057]">
                <Loader2 className="size-4 animate-spin" /> Analysing...
              </div>
            )}
            {!busy && !result && <p className="py-28 text-center font-serif text-xl italic text-[#8C7B70]">Choose a photo to begin.</p>}
            {!busy && result && !result.ok && <p className="border border-[#E3C9C0] bg-[#F6ECE8] px-4 py-3 text-sm text-[#8C3B2E]">{result.error}</p>}
            {!busy && result?.ok && <ResultView r={result} truth={truth} onRetake={() => setCameraOpen(true)} onFeedback={() => setFeedbackTick((t) => t + 1)} />}
          </div>
        </div>
      </section>

      {cameraOpen && (
        <CameraCapture
          eye="right"
          analyze={previewDemoFrame}
          onClose={() => setCameraOpen(false)}
          onCapture={(file) => {
            setCameraOpen(false);
            analyze(file, null, "assisted");
          }}
        />
      )}
    </div>
  );
}

function ResultView({ r, truth, onRetake, onFeedback }: { r: Result; truth: Truth | null; onRetake: () => void; onFeedback: () => void }) {
  const [tab, setTab] = useState<"photo" | "segmentation" | "heatmap">("photo");
  const v = r as V3Decision & Result;
  // Older backend without the v3 fields: nothing to render from.
  if (!v.tier || !v.tier_label) return <p className="text-sm text-[#8C3B2E]">This backend does not return v3 results yet. Pull the latest backend.</p>;

  const retake = v.tier === "retake" || v.retake || v.trust?.passed === false;
  const correct = truth && r.verdict && v.deployment_mode === "validated" ? (truth.label === "pterygium") === (r.verdict.code !== "none") : null;
  const tabs = ([["photo", "Photo", r.images?.photo], ["segmentation", "Outline", r.images?.segmentation], ["heatmap", "Why", r.images?.heatmap]] as const)
    .filter(([, , src]) => !!src);
  const shown = tabs.find(([k]) => k === tab) ?? tabs[0];

  return (
    <div className="space-y-6">
      <DeploymentNotice text={v.deployment_notice} />

      {retake ? (
        <RetakeCard v={v} onRetake={onRetake} />
      ) : (
        <>
          <div className="border border-[#E8E2D9] bg-[#FAF8F5] p-5"><V3Summary v={v} /></div>

          {v.limbus_scan && (
            <div>
              <p className={LABEL}>LimbusScan</p>
              <div className="mt-3"><LimbusScanPanel ls={v.limbus_scan} /></div>
            </div>
          )}

          {shown && (
            <div>
              <div className="flex gap-6 border-b border-[#E8E2D9]">
                {tabs.map(([k, t]) => (
                  <button key={k} onClick={() => setTab(k)}
                    className={`-mb-px border-b pb-2 text-[12px] uppercase tracking-[0.08em] ${shown[0] === k ? "border-[#2C2420] text-[#2C2420]" : "border-transparent text-[#8C7B70]"}`}>
                    {t}
                  </button>
                ))}
              </div>
              <div className="mt-3"><Panel src={shown[2] ?? null} title={shown[1]} /></div>
            </div>
          )}

          {v.case_id && <DoctorFeedback caseId={v.case_id} onSent={onFeedback} />}
        </>
      )}

      <BackendScores r={r as unknown as Record<string, unknown>} />

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E8E2D9] pt-4 text-[12px] text-[#8C7B70]">
        <span>
          {truth && correct != null ? (
            <>
              Actual: <strong className="text-[#1F1916]">{truth.label}</strong>{" "}
              <span className={correct ? "text-[#3F6B4F]" : "text-[#8C3B2E]"}>({correct ? "correct" : "wrong"})</span>
            </>
          ) : (
            "Screening aid, not a diagnosis."
          )}
        </span>
        {r.elapsed_ms != null && <span>{(r.elapsed_ms / 1000).toFixed(1)} s</span>}
      </div>
    </div>
  );
}

function Panel({ src, title }: { src: string | null; title: string }) {
  return (
    <figure>
      {src ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src} alt={title} className="aspect-[4/3] w-full border border-[#E8E2D9] bg-[#F2EEE8] object-contain" />
      ) : (
        <div className="grid aspect-[4/3] place-items-center border border-[#E8E2D9] text-xs text-[#8C7B70]">not available</div>
      )}
      <figcaption className="mt-2 text-[11px] uppercase tracking-[0.12em] text-[#6E6057]">{title}</figcaption>
    </figure>
  );
}
