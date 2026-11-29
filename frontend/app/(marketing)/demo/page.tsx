"use client";

// Public live demo: choose a photo (held-out test image, upload, or camera) and get the screening result.
// Nothing is stored. Held-out images come from the backend; the true label is revealed only after the answer.

import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, Loader2, Shuffle, Smartphone, Upload } from "lucide-react";
import { CameraCapture } from "@/components/asha/camera-capture";
import { previewDemoFrame } from "@/services/asha-api";

// On a phone opened via the laptop's address, "localhost" would be the phone itself: use the page's own host.
const API_URL =
  process.env.NEXT_PUBLIC_API_URL ||
  (typeof window !== "undefined" ? `${window.location.protocol}//${window.location.hostname}:8000` : "http://localhost:8000");

type Verdict = { code: "pterygium" | "possible" | "none"; label: string; confidence: number };
type Grading = { grade: number | null; encroachment_mm: number | null; refer: boolean; referable_mm: number };
type Issue = { check: string; level: "fail" | "warn" | "info"; message: string };
type Result = {
  ok: boolean;
  error?: string;
  retake?: boolean;
  quality?: { issues: Issue[] };
  verdict?: Verdict | null;
  grading?: Grading | null;
  images?: { photo: string | null; segmentation: string | null; heatmap: string | null };
  elapsed_ms?: number;
};
type TestItem = { id: string; label: string; slid_file: string };
type Truth = { label: string; slid_file: string };
type Mode = "heldout" | "upload" | "camera";

const LABEL = "text-[11px] font-medium tracking-[0.22em] uppercase text-[#6E6057]";
const BTN =
  "inline-flex items-center justify-center gap-2 border border-[#2C2420] px-5 py-2.5 text-[12px] tracking-[0.08em] uppercase text-[#2C2420] transition-all duration-300 hover:bg-[#2C2420] hover:text-[#FAF8F5] disabled:opacity-50 disabled:hover:bg-transparent disabled:hover:text-[#2C2420]";
const TONE: Record<Verdict["code"], { text: string; bg: string }> = {
  pterygium: { text: "text-[#8C3B2E]", bg: "bg-[#F6ECE8] border-[#E3C9C0]" },
  possible: { text: "text-[#8A6A1F]", bg: "bg-[#F7F1E1] border-[#E6D8B0]" },
  none: { text: "text-[#3F6B4F]", bg: "bg-[#EDF3EE] border-[#CFE0D3]" },
};

export default function DemoPage() {
  const [mode, setMode] = useState<Mode>("heldout");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<Result | null>(null);
  const [truth, setTruth] = useState<Truth | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [items, setItems] = useState<TestItem[]>([]);
  const fileRef = useRef<HTMLInputElement>(null);
  const phoneRef = useRef<HTMLInputElement>(null);
  const seen = useRef<Set<string>>(new Set());

  useEffect(() => {
    fetch(`${API_URL}/api/demo/testset`)
      .then((r) => r.json())
      .then((t) => setItems(t.items as TestItem[]))
      .catch(() => undefined);
  }, []);

  const analyze = useCallback(async (file: File | Blob, known: Truth | null) => {
    setBusy(true);
    setResult(null);
    setTruth(null);
    try {
      const body = new FormData();
      body.append("image", file, file instanceof File ? file.name : "photo.jpg");
      const res = await fetch(`${API_URL}/api/demo/analyze`, { method: "POST", body });
      setResult((await res.json()) as Result);
      setTruth(known); // revealed only after the model has answered
    } catch {
      setResult({ ok: false, error: "Cannot reach the demo server. Is the backend running?" });
    } finally {
      setBusy(false);
    }
  }, []);

  const draw = async (cls: "any" | "pterygium" | "pinguecula" | "other") => {
    let pool = items.filter((i) => cls === "any" || i.label === cls);
    const fresh = pool.filter((i) => !seen.current.has(i.id));
    if (fresh.length) pool = fresh;
    else seen.current.clear();
    const pick = pool[Math.floor(Math.random() * pool.length)];
    if (!pick) return;
    seen.current.add(pick.id);
    const blob = await (await fetch(`${API_URL}/api/demo/testset/image/${pick.id}`)).blob();
    await analyze(blob, { label: pick.label, slid_file: pick.slid_file });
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
              <div className="mt-6">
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
                    if (f) analyze(f, null);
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
                    if (f) analyze(f, null);
                    e.target.value = "";
                  }}
                />
              </div>
            )}
          </aside>

          <div className="min-h-[420px] border border-[#E8E2D9] bg-white/50 p-6">
            {busy && (
              <div className="flex items-center gap-3 py-24 text-[13px] text-[#6E6057]">
                <Loader2 className="size-4 animate-spin" /> Analysing...
              </div>
            )}
            {!busy && !result && <p className="py-28 text-center font-serif text-xl italic text-[#8C7B70]">Choose a photo to begin.</p>}
            {!busy && result && !result.ok && <p className="border border-[#E3C9C0] bg-[#F6ECE8] px-4 py-3 text-sm text-[#8C3B2E]">{result.error}</p>}
            {!busy && result?.ok && <ResultView r={result} truth={truth} onRetake={() => setCameraOpen(true)} />}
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
            analyze(file, null);
          }}
        />
      )}
    </div>
  );
}

function ResultView({ r, truth, onRetake }: { r: Result; truth: Truth | null; onRetake: () => void }) {
  const v = r.verdict;
  const fails = (r.quality?.issues ?? []).filter((i) => i.level === "fail");
  const pct = v ? Math.min(99, Math.round(v.confidence * 100)) : 0;
  const correct = truth && v ? (truth.label === "pterygium") === (v.code !== "none") : null;

  if (r.retake || !v) {
    return (
      <div className="border border-[#E6D8B0] bg-[#F7F1E1] p-5">
        <p className="font-serif text-2xl text-[#8A6A1F]">Please retake the photo</p>
        <ul className="mt-3 list-disc pl-5 text-sm text-[#5E5149]">
          {fails.map((i) => <li key={i.check}>{i.message}</li>)}
        </ul>
        <button onClick={onRetake} className={BTN + " mt-4"}><Camera className="size-3.5" /> Open camera</button>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className={`border p-5 ${TONE[v.code].bg}`}>
        <div className="flex flex-wrap items-end justify-between gap-3">
          <p className={`font-serif text-3xl font-medium ${TONE[v.code].text}`}>{v.label}</p>
          <p className={`font-serif text-5xl font-medium leading-none ${TONE[v.code].text}`}>
            {pct}%<span className="ml-2 text-[11px] font-sans uppercase tracking-[0.18em] text-[#6E6057]">confidence</span>
          </p>
        </div>
      </div>

      {r.grading && (
        <div className="grid grid-cols-3 gap-px border border-[#E8E2D9] bg-[#E8E2D9]">
          <Stat label="Grade" value={r.grading.grade ? `${r.grading.grade} of 3` : "-"} />
          <Stat label="Onto cornea" value={r.grading.encroachment_mm != null ? `${r.grading.encroachment_mm} mm` : "-"} />
          <Stat label="Refer to eye doctor" value={r.grading.refer ? "Yes" : "No"} />
        </div>
      )}

      {r.images && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <Panel src={r.images.photo} title="Photo" />
          <Panel src={r.images.segmentation} title="Outline" />
          <Panel src={r.images.heatmap} title="Why" />
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[#E8E2D9] pt-4 text-[12px] text-[#8C7B70]">
        <span>
          {truth ? (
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

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="bg-[#FAF8F5] px-4 py-5">
      <p className="font-serif text-3xl font-medium leading-none text-[#1F1916]">{value}</p>
      <p className="mt-2 text-[11px] tracking-[0.04em] text-[#8C7B70]">{label}</p>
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
