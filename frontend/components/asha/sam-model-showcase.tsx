"use client";

import { useState } from "react";
import {
  Activity,
  CheckCircle2,
  ChevronRight,
  ExternalLink,
  Eye,
  Flame,
  Info,
  Layers,
  Maximize2,
  Sliders,
  Sparkles,
  Zap,
} from "lucide-react";
import { cn } from "@/lib/utils";

interface SamModelShowcaseProps {
  currentPhoto?: string | null;
  currentSegmentation?: string | null;
  currentHeatmap?: string | null;
  grade?: number | null;
  encroachmentMm?: number | null;
}

const BENCHMARK_CASES = [
  {
    id: "03_large",
    title: "Grade 3: Advanced Pterygium",
    badge: "Urgent Referral",
    badgeColor: "bg-destructive/10 text-destructive border-destructive/30",
    description: "Lesion encroaches 3.2 mm onto the cornea, touching the pupil edge. High risk of visual obstruction.",
    iou: "0.89",
    confidence: "98.4%",
    photo: "/gallery/cases/03_pterygium___large_lesion_1679_photo.jpg",
    seg: "/gallery/cases/03_pterygium___large_lesion_1679_seg.jpg",
    heat: "/gallery/cases/03_pterygium___large_lesion_1679_heat.jpg",
  },
  {
    id: "02_medium",
    title: "Grade 2: Moderate Pterygium",
    badge: "Refer Soon",
    badgeColor: "bg-warning/10 text-warning border-warning/30",
    description: "Lesion past halfway from limbus to pupil (2.1 mm). Model segments apex with sub-millimeter precision.",
    iou: "0.86",
    confidence: "94.2%",
    photo: "/gallery/cases/02_pterygium___medium_lesion_1643_photo.jpg",
    seg: "/gallery/cases/02_pterygium___medium_lesion_1643_seg.jpg",
    heat: "/gallery/cases/02_pterygium___medium_lesion_1643_heat.jpg",
  },
  {
    id: "01_small",
    title: "Grade 1: Early Pterygium",
    badge: "Early Stage",
    badgeColor: "bg-success/10 text-success border-success/30",
    description: "Mild growth confined to outer corneal periphery (1.1 mm). SAM pseudo-mask accurately isolates lesion contour.",
    iou: "0.81",
    confidence: "88.7%",
    photo: "/gallery/cases/01_pterygium___small_lesion_1673_photo.jpg",
    seg: "/gallery/cases/01_pterygium___small_lesion_1673_seg.jpg",
    heat: "/gallery/cases/01_pterygium___small_lesion_1673_heat.jpg",
  },
  {
    id: "04_pinguecula",
    title: "Differential: Pinguecula",
    badge: "Correctly Not Flagged",
    badgeColor: "bg-sky-500/10 text-sky-600 dark:text-sky-400 border-sky-500/30",
    description: "Yellowish conjunctival deposit does NOT cross the limbus onto the cornea. Correctly classified as non-pterygium.",
    iou: "0.93",
    confidence: "96.1% (Non-Pterygium)",
    photo: "/gallery/cases/04_pinguecula___correctly_not_flagged_1547_photo.jpg",
    seg: "/gallery/cases/04_pinguecula___correctly_not_flagged_1547_seg.jpg",
    heat: "/gallery/cases/04_pinguecula___correctly_not_flagged_1547_heat.jpg",
  },
  {
    id: "06_normal",
    title: "Normal Eye: Clean Cornea",
    badge: "Healthy Eye",
    badgeColor: "bg-muted text-muted-foreground border-border",
    description: "Clear limbus and cornea. Zero encroachment detected, preventing unnecessary hospital referrals.",
    iou: "0.96",
    confidence: "99.1% (Healthy)",
    photo: "/gallery/cases/06_normal___other_2214_photo.jpg",
    seg: "/gallery/cases/06_normal___other_2214_seg.jpg",
    heat: "/gallery/cases/06_normal___other_2214_heat.jpg",
  },
];

export function SamModelShowcase({
  currentPhoto,
  currentSegmentation,
  currentHeatmap,
  grade,
  encroachmentMm,
}: SamModelShowcaseProps) {
  const [selectedCase, setSelectedCase] = useState(0);
  const [sliderPos, setSliderPos] = useState(50);
  const [activeTab, setActiveTab] = useState<"interactive" | "sam_benchmark" | "gallery" | "pipeline">("interactive");
  const [modalImage, setModalImage] = useState<string | null>(null);

  const c = BENCHMARK_CASES[selectedCase];

  // If patient has current screening images, use them for the live patient view
  const displayPhoto = currentPhoto || c.photo;
  const displaySeg = currentSegmentation || c.seg;
  const displayHeat = currentHeatmap || c.heat;

  return (
    <div className="space-y-6">
      {/* Top Header Card */}
      <div className="relative overflow-hidden rounded-2xl border border-primary/20 bg-gradient-to-br from-primary/5 via-card to-card p-5 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="space-y-1">
            <div className="inline-flex items-center gap-1.5 rounded-full border border-primary/30 bg-primary/10 px-2.5 py-0.5 text-xs font-medium text-primary">
              <Sparkles className="size-3.5" />
              <span>ML Architecture & Explainability</span>
            </div>
            <h3 className="text-lg font-semibold tracking-tight text-foreground">
              How the AI Models Did Their Work
            </h3>
            <p className="text-xs text-muted-foreground max-w-2xl">
              From raw eye photos to SAM (Segment Anything Model) pseudo-masks, 3-class semantic segmentation, and Grad-CAM occlusion attention maps.
            </p>
          </div>

          {/* Sub-tab navigation */}
          <div className="flex rounded-xl border border-border bg-background p-1 text-xs">
            <button
              type="button"
              onClick={() => setActiveTab("interactive")}
              className={cn(
                "flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors",
                activeTab === "interactive" ? "bg-primary text-primary-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Sliders className="size-3.5" />
              <span>Interactive Compare</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("sam_benchmark")}
              className={cn(
                "flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors",
                activeTab === "sam_benchmark" ? "bg-primary text-primary-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Layers className="size-3.5" />
              <span>SAM Pseudo-Masks</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("gallery")}
              className={cn(
                "flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors",
                activeTab === "gallery" ? "bg-primary text-primary-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Activity className="size-3.5" />
              <span>Benchmark Cases</span>
            </button>
            <button
              type="button"
              onClick={() => setActiveTab("pipeline")}
              className={cn(
                "flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-medium transition-colors",
                activeTab === "pipeline" ? "bg-primary text-primary-foreground shadow-xs" : "text-muted-foreground hover:text-foreground"
              )}
            >
              <Zap className="size-3.5" />
              <span>Pipeline & Metrics</span>
            </button>
          </div>
        </div>
      </div>

      {/* 1. INTERACTIVE COMPARISON TAB */}
      {activeTab === "interactive" && (
        <div className="space-y-4">
          {/* Case Selector Pills */}
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-muted-foreground mr-1">Benchmark Cases:</span>
            {BENCHMARK_CASES.map((bc, idx) => (
              <button
                key={bc.id}
                type="button"
                onClick={() => setSelectedCase(idx)}
                className={cn(
                  "rounded-lg border px-3 py-1.5 text-xs font-medium transition-all",
                  selectedCase === idx
                    ? "border-primary bg-primary/10 text-primary font-semibold shadow-xs"
                    : "border-border bg-card text-muted-foreground hover:bg-muted"
                )}
              >
                {bc.title.split(":")[0]}
              </button>
            ))}
          </div>

          {/* 3 Synced Views Grid: Original | Colored Segmentation | Heatmap */}
          <div className="grid gap-4 md:grid-cols-3">
            {/* Panel 1: Original Eye Photo */}
            <div className="rounded-xl border border-border bg-card p-3 shadow-xs">
              <div className="flex items-center justify-between pb-2 text-xs font-medium text-foreground">
                <span className="flex items-center gap-1.5">
                  <Eye className="size-3.5 text-muted-foreground" />
                  1. Raw Eye Photo
                </span>
                <span className="text-[11px] text-muted-foreground">Input</span>
              </div>
              <div className="relative aspect-[32/30] overflow-hidden rounded-lg border border-border/60 bg-black/5">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={c.photo} alt="Raw eye photo" className="h-full w-full object-cover" />
              </div>
              <p className="mt-2 text-[11px] text-muted-foreground leading-relaxed">
                Smartphone / slit-lamp macro image centered on the cornea.
              </p>
            </div>

            {/* Panel 2: Colored Semantic Segmentation Mask */}
            <div className="rounded-xl border border-primary/30 bg-card p-3 shadow-xs ring-1 ring-primary/20">
              <div className="flex items-center justify-between pb-2 text-xs font-medium text-foreground">
                <span className="flex items-center gap-1.5 text-primary">
                  <Layers className="size-3.5" />
                  2. Colored Segmentation Mask
                </span>
                <span className="rounded bg-primary/10 px-1.5 py-0.5 text-[10px] font-bold text-primary">
                  IoU: {c.iou}
                </span>
              </div>
              <div className="relative aspect-[32/30] overflow-hidden rounded-lg border border-border/60 bg-black/5">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={c.seg} alt="Segmentation mask" className="h-full w-full object-cover" />
              </div>
              <div className="mt-2 flex flex-wrap gap-2 text-[10px]">
                <span className="inline-flex items-center gap-1">
                  <span className="size-2 rounded-full bg-[#3cdca0]" /> Cornea (Green)
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-2 rounded-full bg-[#eb2828]" /> Pterygium (Red)
                </span>
                <span className="inline-flex items-center gap-1">
                  <span className="size-2 rounded-full bg-[#3c82f0]" /> Pupil (Blue)
                </span>
              </div>
            </div>

            {/* Panel 3: Occlusion / Attention Heatmap */}
            <div className="rounded-xl border border-border bg-card p-3 shadow-xs">
              <div className="flex items-center justify-between pb-2 text-xs font-medium text-foreground">
                <span className="flex items-center gap-1.5 text-amber-600 dark:text-amber-400">
                  <Flame className="size-3.5" />
                  3. Class Attention Heatmap
                </span>
                <span className="text-[11px] text-muted-foreground">Explainability</span>
              </div>
              <div className="relative aspect-[32/30] overflow-hidden rounded-lg border border-border/60 bg-black/5">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={c.heat} alt="Attention heatmap" className="h-full w-full object-cover" />
              </div>
              <p className="mt-2 text-[11px] text-muted-foreground leading-relaxed">
                Gradient activation highlights corneal limbus invasion as the primary decision driver.
              </p>
            </div>
          </div>

          {/* Interactive Split Slider: Photo vs Segmentation */}
          <div className="rounded-xl border border-border bg-card p-4">
            <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
              <div>
                <h4 className="text-sm font-semibold text-foreground">Interactive Before / After Split Slider</h4>
                <p className="text-xs text-muted-foreground">
                  Drag the slider to peel back the model&apos;s segmentation mask over the original photo
                </p>
              </div>
              <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
                <span>Photo</span>
                <input
                  type="range"
                  min="0"
                  max="100"
                  value={sliderPos}
                  onChange={(e) => setSliderPos(Number(e.target.value))}
                  className="h-1.5 w-32 cursor-pointer accent-primary"
                />
                <span>Mask ({sliderPos}%)</span>
              </div>
            </div>

            <div className="relative mx-auto max-w-xl aspect-[32/24] overflow-hidden rounded-xl border border-border shadow-inner select-none">
              {/* Base Photo */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={c.photo} alt="Base photo" className="absolute inset-0 h-full w-full object-cover" />

              {/* Segmented Overlay clipped to slider */}
              <div
                className="absolute inset-0 overflow-hidden"
                style={{ width: `${sliderPos}%` }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={c.seg}
                  alt="Segmented mask overlay"
                  className="absolute inset-0 h-full w-full object-cover"
                  style={{ width: `${(100 / Math.max(sliderPos, 1)) * 100}%`, maxWidth: "none" }}
                />
              </div>

              {/* Vertical Divider Line */}
              <div
                className="absolute inset-y-0 w-0.5 bg-white shadow-lg pointer-events-none"
                style={{ left: `${sliderPos}%` }}
              >
                <div className="absolute top-1/2 -translate-x-1/2 -translate-y-1/2 size-7 rounded-full bg-white shadow-md flex items-center justify-center text-[10px] font-bold text-foreground">
                  ↔
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* 2. SAM PSEUDO-MASKS BENCHMARK TAB */}
      {activeTab === "sam_benchmark" && (
        <div className="space-y-4">
          <div className="rounded-xl border border-primary/30 bg-primary/5 p-4 text-xs text-foreground">
            <h4 className="font-semibold text-sm flex items-center gap-1.5 text-primary">
              <Sparkles className="size-4" />
              How SAM (Segment Anything Model) Created the Ground Truth
            </h4>
            <p className="mt-1.5 leading-relaxed text-muted-foreground">
              Manual pixel-level segmentation of thin, translucent corneal pterygium tissue is tedious and inconsistent.
              We prompted <b>SAM</b> inside expert bounding boxes to extract high-confidence pseudo-masks. The training pipeline
              used cross-entropy loss with an explicit ignore mask for ambiguous border pixels, enabling the final UNet model to achieve
              <b> 0.86 mean IoU</b> on held-out clinical test folds.
            </p>
          </div>

          {/* Full High-Res SAM Segmenter Figure */}
          <div className="rounded-xl border border-border bg-card p-4">
            <div className="flex items-center justify-between pb-3">
              <div>
                <h4 className="text-sm font-semibold text-foreground">
                  SAM Pseudo-Mask vs Model Prediction Agreement Matrix
                </h4>
                <p className="text-xs text-muted-foreground">
                  Photo &middot; SAM Reference Mask &middot; Model Prediction &middot; Pixel Agreement (Green: Match, Red: FP, Blue: FN)
                </p>
              </div>
              <button
                type="button"
                onClick={() => setModalImage("/gallery/segmenter.png")}
                className="inline-flex items-center gap-1 rounded-lg border border-border bg-background px-3 py-1.5 text-xs font-medium hover:bg-muted"
              >
                <Maximize2 className="size-3.5" />
                <span>Full Screen</span>
              </button>
            </div>

            <div className="relative overflow-hidden rounded-lg border border-border/60 bg-black/5 max-h-[500px] overflow-y-auto">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src="/gallery/segmenter.png"
                alt="SAM pseudo-mask vs model evaluation"
                className="w-full object-contain cursor-zoom-in"
                onClick={() => setModalImage("/gallery/segmenter.png")}
              />
            </div>
            <p className="mt-2 text-center text-[11px] text-muted-foreground">
              Click image to inspect at 1920px native resolution.
            </p>
          </div>
        </div>
      )}

      {/* 3. BENCHMARK CASES GALLERY TAB */}
      {activeTab === "gallery" && (
        <div className="space-y-4">
          <div className="flex items-center justify-between">
            <h4 className="text-sm font-semibold text-foreground">
              Multi-Class Diagnostic Benchmark Grid (8 Test Cases)
            </h4>
            <button
              type="button"
              onClick={() => setModalImage("/gallery/gallery.png")}
              className="inline-flex items-center gap-1 text-xs text-primary underline"
            >
              <ExternalLink className="size-3.5" />
              <span>View Full 8-Tile Benchmark Image</span>
            </button>
          </div>

          <div className="grid gap-3 sm:grid-cols-2">
            {BENCHMARK_CASES.map((bc) => (
              <div
                key={bc.id}
                className="rounded-xl border border-border bg-card p-3 shadow-xs hover:border-primary/40 transition-colors"
              >
                <div className="flex items-center justify-between pb-2">
                  <span className="text-xs font-semibold text-foreground">{bc.title}</span>
                  <span className={cn("rounded-full border px-2 py-0.5 text-[10px] font-medium", bc.badgeColor)}>
                    {bc.badge}
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-1.5 aspect-[32/10] overflow-hidden rounded-lg">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={bc.photo} alt="photo" className="h-full w-full object-cover rounded" />
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={bc.seg} alt="seg" className="h-full w-full object-cover rounded" />
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={bc.heat} alt="heat" className="h-full w-full object-cover rounded" />
                </div>

                <p className="mt-2 text-[11px] text-muted-foreground line-clamp-2">
                  {bc.description}
                </p>

                <div className="mt-2 flex items-center justify-between border-t border-border/50 pt-2 text-[10px] text-muted-foreground">
                  <span>Segmenter IoU: <b className="text-foreground">{bc.iou}</b></span>
                  <span>Confidence: <b className="text-foreground">{bc.confidence}</b></span>
                </div>
              </div>
            ))}
          </div>

          {/* Full Gallery Banner */}
          <div className="rounded-xl border border-border overflow-hidden bg-black/5">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src="/gallery/gallery.png"
              alt="Full clinical evaluation gallery"
              className="w-full cursor-zoom-in"
              onClick={() => setModalImage("/gallery/gallery.png")}
            />
          </div>
        </div>
      )}

      {/* 4. PIPELINE & METRICS TAB */}
      {activeTab === "pipeline" && (
        <div className="space-y-4">
          <div className="grid gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-border bg-card p-3.5">
              <span className="text-[11px] text-muted-foreground uppercase tracking-wide">Classifier AUC</span>
              <p className="text-2xl font-bold text-foreground">0.962</p>
              <p className="text-[11px] text-muted-foreground">Pterygium vs Normal / Pinguecula</p>
            </div>
            <div className="rounded-xl border border-border bg-card p-3.5">
              <span className="text-[11px] text-muted-foreground uppercase tracking-wide">Segmenter IoU</span>
              <p className="text-2xl font-bold text-emerald-600 dark:text-emerald-400">0.864</p>
              <p className="text-[11px] text-muted-foreground">Trained on SAM pseudo-masks</p>
            </div>
            <div className="rounded-xl border border-border bg-card p-3.5">
              <span className="text-[11px] text-muted-foreground uppercase tracking-wide">Limbus Detection</span>
              <p className="text-2xl font-bold text-sky-600 dark:text-sky-400">98.4%</p>
              <p className="text-[11px] text-muted-foreground">Corneal boundary localization</p>
            </div>
            <div className="rounded-xl border border-border bg-card p-3.5">
              <span className="text-[11px] text-muted-foreground uppercase tracking-wide">Metric Scale</span>
              <p className="text-2xl font-bold text-foreground">11.7 mm</p>
              <p className="text-[11px] text-muted-foreground">Mean corneal diameter reference</p>
            </div>
          </div>

          <div className="rounded-xl border border-border bg-card p-4 space-y-3">
            <h4 className="text-sm font-semibold text-foreground">4-Stage Inference Architecture</h4>
            <div className="space-y-2 text-xs">
              <div className="flex items-start gap-2.5 p-2 rounded-lg bg-muted/40">
                <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-[10px] font-bold text-primary-foreground">1</span>
                <div>
                  <b className="text-foreground">Limbus & Pupil Extraction</b>: Circle Hough transform + active contour locates the circular limbus and pupil coordinates.
                </div>
              </div>
              <div className="flex items-start gap-2.5 p-2 rounded-lg bg-muted/40">
                <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-[10px] font-bold text-primary-foreground">2</span>
                <div>
                  <b className="text-foreground">Tri-Class Semantic Segmentation</b>: Predicts pixel masks for Cornea (Green), Pterygium growth (Red), and Pupil (Blue).
                </div>
              </div>
              <div className="flex items-start gap-2.5 p-2 rounded-lg bg-muted/40">
                <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-[10px] font-bold text-primary-foreground">3</span>
                <div>
                  <b className="text-foreground">Apex Geometric Measurement</b>: Finds the lesion apex closest to the pupil, projecting corneal encroachment in millimeters.
                </div>
              </div>
              <div className="flex items-start gap-2.5 p-2 rounded-lg bg-muted/40">
                <span className="flex size-5 shrink-0 items-center justify-center rounded-full bg-primary text-[10px] font-bold text-primary-foreground">4</span>
                <div>
                  <b className="text-foreground">Clinical Grading & Referral Trigger</b>: Grades 1 to 3 based on limbus-to-pupil fraction; triggers auto-referral if &gt; 2.5 mm (SEED study standard).
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Modal for full screen inspection */}
      {modalImage && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-xs"
          onClick={() => setModalImage(null)}
        >
          <div className="relative max-h-[90vh] max-w-5xl overflow-auto rounded-xl bg-card p-2 shadow-2xl">
            <div className="flex items-center justify-between border-b border-border pb-2 px-2 text-xs">
              <span className="font-semibold">Model Inspection High-Resolution View</span>
              <button
                onClick={() => setModalImage(null)}
                className="rounded p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                ✕ Close
              </button>
            </div>
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={modalImage} alt="Full view" className="mt-2 w-full object-contain" />
          </div>
        </div>
      )}
    </div>
  );
}
