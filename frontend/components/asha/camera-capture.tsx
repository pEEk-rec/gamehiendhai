"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, Loader2, RefreshCw, Smartphone, X } from "lucide-react";
import type { FramePreview } from "@/services/asha-api";

// Live camera capture for the eye photo.
//
// On a Mac, a nearby iPhone shows up as an ordinary camera through Continuity
// Camera, so it is listed here like any webcam. We pick it automatically when
// it is connected, and the captured frame goes straight into the screening as a
// File — no saving to disk and re-uploading.
//
// While the camera is open, a downscaled frame is sent to the screening models
// about once a second (never more than one request in flight). The result is
// drawn over the video — the eye and any growth found — with a quality verdict,
// so the worker knows the photo will be usable before pressing Capture.

const PHONE_CAMERA = /iphone|ipad|continuity|desk view/i;
const DESK_VIEW = /desk view/i;
// On the phone itself: the main rear camera, not the selfie or a zoom/ultra-wide lens.
const REAR_CAMERA = /back|rear|environment/i;
const EXTRA_LENS = /ultra|tele|wide|dual|triple|zoom/i;
const PREVIEW_EVERY_MS = 1000;
const PREVIEW_SIDE = 640;

type Props = {
  eye: string;
  // Runs the screening models on one live frame; omit to turn the live check off.
  analyze?: (frame: Blob, signal: AbortSignal) => Promise<FramePreview>;
  onCapture: (file: File) => void;
  onClose: () => void;
};

export function CameraCapture({ eye, analyze, onCapture, onClose }: Props) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const [devices, setDevices] = useState<MediaDeviceInfo[]>([]);
  const [deviceId, setDeviceId] = useState<string>("");
  const [error, setError] = useState<string | null>(() =>
    typeof navigator !== "undefined" && !navigator.mediaDevices?.getUserMedia
      ? "This browser cannot open a camera. Use Chrome or Safari on http://localhost."
      : null,
  );
  // The camera whose video has started; the capture button waits for it.
  const [readyId, setReadyId] = useState("");
  const ready = !!deviceId && readyId === deviceId;
  const [preview, setPreview] = useState<FramePreview | null>(null);
  const [previewError, setPreviewError] = useState(false);
  const [videoSize, setVideoSize] = useState<[number, number]>([0, 0]);
  const guide = guideStatus(analyze ? preview : null, videoSize);
  const view = videoSize[0] ? eyeCrop(null, videoSize) : null;

  const stopStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }, []);

  // Set once the worker picks a camera themselves; after that we never switch for them.
  const userPicked = useRef(false);

  // List cameras, preferring a connected iPhone over the built-in webcam. An
  // iPhone that shows up later (Continuity Camera can take a few seconds) is
  // switched to automatically unless a camera was chosen by hand.
  const refreshDevices = useCallback(async () => {
    const all = await navigator.mediaDevices.enumerateDevices();
    const cams = all.filter((d) => d.kind === "videoinput" && d.deviceId);
    setDevices((prev) =>
      prev.length === cams.length && prev.every((p, i) => p.deviceId === cams[i].deviceId && p.label === cams[i].label) ? prev : cams,
    );
    setDeviceId((current) => {
      const phone = cams.find((c) => PHONE_CAMERA.test(c.label) && !DESK_VIEW.test(c.label));
      const stillThere = current && cams.some((c) => c.deviceId === current);
      if (stillThere && (userPicked.current || current === phone?.deviceId)) return current;
      const rear = cams.find((c) => REAR_CAMERA.test(c.label) && !EXTRA_LENS.test(c.label))
        || cams.find((c) => REAR_CAMERA.test(c.label));
      const best = (phone || rear || cams[0])?.deviceId || "";
      return stillThere && !phone ? current : best;
    });
  }, []);

  const pick = (id: string) => {
    userPicked.current = true;
    setDeviceId(id);
  };

  // First open: ask for permission (labels stay blank until granted), then list.
  useEffect(() => {
    if (!navigator.mediaDevices?.getUserMedia) return;
    let cancelled = false;
    (async () => {
      try {
        const probe = await navigator.mediaDevices.getUserMedia({ video: { facingMode: { ideal: "environment" } } });
        // List while the probe is still running: Safari only reports every
        // camera (with names) while one is live.
        try { if (!cancelled) await refreshDevices(); } finally { probe.getTracks().forEach((t) => t.stop()); }
      } catch (e) {
        if (!cancelled) setError(describeError(e));
      }
    })();
    // An iPhone that connects after the dialog opened appears here. Safari does
    // not always fire "devicechange", so also look again every few seconds.
    const onChange = () => { refreshDevices().catch(() => {}); };
    navigator.mediaDevices.addEventListener?.("devicechange", onChange);
    const poll = setInterval(onChange, 3000);
    return () => {
      cancelled = true;
      clearInterval(poll);
      navigator.mediaDevices.removeEventListener?.("devicechange", onChange);
    };
  }, [refreshDevices]);

  // Start the selected camera at the highest resolution it offers.
  useEffect(() => {
    if (!deviceId) return;
    let cancelled = false;
    stopStream();
    navigator.mediaDevices
      .getUserMedia({
        video: {
          deviceId: { exact: deviceId },
          width: { ideal: 3840 },
          height: { ideal: 2160 },
        },
      })
      .then((stream) => {
        if (cancelled) { stream.getTracks().forEach((t) => t.stop()); return; }
        streamRef.current = stream;
        setError(null);
        if (videoRef.current) videoRef.current.srcObject = stream;
      })
      .catch((e) => { if (!cancelled) setError(describeError(e)); });
    return () => { cancelled = true; };
  }, [deviceId, stopStream]);

  useEffect(() => stopStream, [stopStream]);

  // Live analysis loop: one frame at a time, waiting for each answer.
  useEffect(() => {
    if (!ready || error || !analyze) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const ctrl = new AbortController();
    const canvas = document.createElement("canvas");
    const tick = async () => {
      const video = videoRef.current;
      if (stopped || !video || !video.videoWidth) { timer = setTimeout(tick, PREVIEW_EVERY_MS); return; }
      const scale = Math.min(1, PREVIEW_SIDE / Math.max(video.videoWidth, video.videoHeight));
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      canvas.getContext("2d")?.drawImage(video, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise<Blob | null>((r) => canvas.toBlob(r, "image/jpeg", 0.85));
      if (blob && !stopped) {
        try {
          const result = await analyze(blob, ctrl.signal);
          if (!stopped) { setPreview(result); setPreviewError(false); }
        } catch {
          if (!stopped) setPreviewError(true);
        }
      }
      if (!stopped) timer = setTimeout(tick, PREVIEW_EVERY_MS);
    };
    timer = setTimeout(tick, 300);
    return () => { stopped = true; ctrl.abort(); clearTimeout(timer); setPreview(null); };
  }, [ready, error, analyze, deviceId]);

  const capture = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    // Keep only the eye, not the face and room around it.
    const [x, y, cw, ch] = eyeCrop(preview, [video.videoWidth, video.videoHeight]);
    const canvas = document.createElement("canvas");
    canvas.width = cw;
    canvas.height = ch;
    canvas.getContext("2d")?.drawImage(video, x, y, cw, ch, 0, 0, cw, ch);
    canvas.toBlob(
      (blob) => {
        if (!blob) { setError("Could not capture the photo. Try again."); return; }
        const stamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
        stopStream();
        onCapture(new File([blob], `${eye}-eye-${stamp}.jpg`, { type: "image/jpeg" }));
      },
      "image/jpeg",
      0.92,
    );
  };

  const close = () => { stopStream(); onClose(); };
  const current = devices.find((d) => d.deviceId === deviceId);
  const usingPhone = current ? PHONE_CAMERA.test(current.label) : false;
  const hasPhone = devices.some((d) => PHONE_CAMERA.test(d.label));

  return (
    <div className="space-y-3 rounded-xl border border-border p-3">
      <div className="flex items-center justify-between gap-2">
        <p className="flex items-center gap-2 text-sm font-medium">
          {usingPhone ? <Smartphone className="size-4" /> : <Camera className="size-4" />}
          {usingPhone ? "iPhone camera" : "Camera"}
        </p>
        <button type="button" onClick={close} className="rounded-md p-1 text-muted-foreground hover:text-foreground" aria-label="Close camera">
          <X className="size-4" />
        </button>
      </div>

      {/* Always visible, so the worker can see which cameras the browser found. */}
      <div className="flex items-center gap-2">
        <select
          className="min-w-0 flex-1 rounded-lg border border-border bg-background px-3 py-2 text-sm"
          value={deviceId}
          onChange={(e) => pick(e.target.value)}
          aria-label="Camera"
          disabled={devices.length === 0}
        >
          {devices.length === 0 && <option value="">Looking for cameras...</option>}
          {devices.map((d, i) => (
            <option key={d.deviceId} value={d.deviceId}>
              {d.label || `Camera ${i + 1}`}{PHONE_CAMERA.test(d.label) ? " (iPhone)" : ""}
            </option>
          ))}
        </select>
        <button
          type="button"
          onClick={() => refreshDevices().catch(() => {})}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-border px-3 py-2 text-sm"
          title="Look for cameras again"
        >
          <RefreshCw className="size-4" /> Refresh
        </button>
      </div>
      <p className="-mt-1 text-[11px] text-muted-foreground">
        {devices.length} camera{devices.length === 1 ? "" : "s"} found{hasPhone ? ", iPhone connected" : ""}
      </p>

      {error ? (
        <p className="rounded-lg bg-destructive/10 p-3 text-sm text-destructive">{error}</p>
      ) : (
        // Only the eye area of the camera is shown (the same box a photo is cut to), not the whole tall frame.
        <div className="relative overflow-hidden rounded-lg bg-black" style={{ aspectRatio: view ? `${view[2]} / ${view[3]}` : "4 / 3" }}>
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            onLoadedMetadata={(e) => {
              setVideoSize([e.currentTarget.videoWidth, e.currentTarget.videoHeight]);
              setReadyId(deviceId);
            }}
            className="absolute h-auto max-w-none"
            style={view
              ? { width: `${(videoSize[0] / view[2]) * 100}%`, left: `${(-view[0] / view[2]) * 100}%`, top: `${(-view[1] / view[3]) * 100}%` }
              : { width: "100%", left: 0, top: 0 }}
          />
          {ready && view && (
            // The viewBox is the visible part of the frame, so fractions still map onto the picture.
            <svg
              className="pointer-events-none absolute inset-0 h-full w-full"
              viewBox={view.join(" ")}
              preserveAspectRatio="xMidYMid meet"
              aria-hidden
            >
              <EyeGuide size={videoSize} tone={guide.tone} />
              {preview?.pterygium_box && <BoxMark box={preview.pterygium_box} size={videoSize} color="#f87171" label="Growth" />}
            </svg>
          )}
          {ready && (
            <p
              className={`absolute inset-x-0 top-2 mx-auto w-fit max-w-[90%] rounded-full px-3 py-1 text-center text-xs font-medium text-white ${
                guide.tone === "ok" ? "bg-emerald-600/90" : guide.tone === "adjust" ? "bg-amber-600/90" : "bg-black/60"
              }`}
              aria-live="polite"
            >
              {guide.text}
            </p>
          )}
          {!ready && <p className="absolute inset-0 grid place-items-center text-sm text-white/70">Starting camera…</p>}
        </div>
      )}

      {ready && !error && analyze && <LiveVerdict preview={preview} failed={previewError} />}

      {!hasPhone && !error && (
        <details className="text-xs text-muted-foreground">
          <summary className="cursor-pointer">iPhone not in the list?</summary>
          <ol className="mt-1 list-decimal space-y-0.5 pl-5">
            <li>On the iPhone: Settings &rsaquo; General &rsaquo; AirPlay &amp; Continuity &rsaquo; turn on <b>Continuity Camera</b>.</li>
            <li>Same Apple ID on the iPhone and the Mac, with Wi-Fi and Bluetooth on (even with a cable).</li>
            <li>Tap <b>Trust</b> on the iPhone if it asks about this computer.</li>
            <li><b>Lock the iPhone</b> and hold it still, rear camera facing out (landscape works best).</li>
            <li>Wait a few seconds; it appears here by itself, or press Refresh.</li>
          </ol>
        </details>
      )}

      <button
        type="button"
        onClick={capture}
        disabled={!ready || !!error}
        className={`w-full rounded-lg px-4 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-40 ${
          preview && !preview.ready ? "bg-primary/60" : "bg-primary"
        }`}
      >
        {preview && !preview.ready ? `Capture ${eye} eye anyway` : `Capture ${eye} eye`}
      </button>
    </div>
  );
}

function describeError(e: unknown): string {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError") return "Camera access was blocked. Allow the camera in the browser's address bar, then try again.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "No camera found. Connect the iPhone or a webcam and press Refresh.";
  if (name === "NotReadableError") return "The camera is in use by another app (FaceTime, Zoom…). Close it and try again.";
  return "Could not open the camera.";
}

function BoxMark({ box, size, color, label }: { box: [number, number, number, number]; size: [number, number]; color: string; label: string }) {
  const [w, h] = size;
  const stroke = Math.max(2, w / 300);
  const x = box[0] * w, y = box[1] * h;
  return (
    <g>
      <rect x={x} y={y} width={(box[2] - box[0]) * w} height={(box[3] - box[1]) * h}
        fill="none" stroke={color} strokeWidth={stroke} rx={stroke * 2} />
      <text x={x + stroke * 2} y={Math.max(y - stroke * 2, w / 40)} fill={color} fontSize={w / 40} fontWeight={600}>{label}</text>
    </g>
  );
}

function LiveVerdict({ preview, failed }: { preview: FramePreview | null; failed: boolean }) {
  if (!preview) {
    return (
      <p className="flex items-center gap-2 text-xs text-muted-foreground">
        {failed ? "Live check unavailable — you can still capture." : (<><Loader2 className="size-3 animate-spin" /> Checking the picture…</>)}
      </p>
    );
  }
  const fail = preview.quality.issues.find((i) => i.level === "fail");
  const warn = preview.quality.issues.find((i) => i.level === "warn");
  const p = preview.pterygium_probability;
  const tone = fail ? "bg-destructive/10 text-destructive" : warn ? "bg-amber-500/10 text-amber-700 dark:text-amber-300" : "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300";
  return (
    <div className={`space-y-1 rounded-lg p-2.5 text-xs ${tone}`} aria-live="polite">
      <p className="font-medium">{fail ? fail.message : warn ? warn.message : "Good picture — hold steady and capture."}</p>
      {preview.available && (
        <p className="opacity-80">
          {preview.cornea_found === false ? "Eye not found" : preview.cornea_found ? "Eye found" : null}
          {p != null && ` · growth likelihood ${Math.round(p * 100)}%${preview.suspected ? " (suspected)" : ""}`}
          {preview.grade ? ` · grade ${preview.grade}` : ""}
          {preview.encroachment_mm ? ` · ~${preview.encroachment_mm} mm` : ""}
        </p>
      )}
      {failed && <p className="opacity-70">Live check paused (connection) — retrying.</p>}
    </div>
  );
}

// --- Eye guide -------------------------------------------------------------
// An eye-shaped box in the middle of the frame, with the rest dimmed, so the
// ASHA worker knows where to hold the eye. With the live check on, it turns
// green once the cornea sits in the box at a usable size.

function guideGeometry([w, h]: [number, number]) {
  const gw = Math.min(w * 0.8, h * 1.45); // eye width on screen
  const gh = gw * 0.56; // almond height (corner to corner is gw)
  return { cx: w / 2, cy: h / 2, gw, gh, iris: gh * 0.42 };
}

// The part of the frame that is saved: a 4:3 box around the cornea the live
// check found (about three corneas wide, so the white of the eye on both sides
// stays in), or around the guide box when no cornea was found.
const MIN_CROP_SIDE = 800;

function eyeCrop(preview: FramePreview | null, [w, h]: [number, number]): [number, number, number, number] {
  const g = guideGeometry([w, h]);
  let cx = g.cx, cy = g.cy, cw = g.gw * 1.15;
  const box = preview?.cornea_found ? preview.cornea_box : null;
  if (box) {
    cx = ((box[0] + box[2]) / 2) * w;
    cy = ((box[1] + box[3]) / 2) * h;
    cw = (box[2] - box[0]) * w * 3;
  }
  cw = Math.min(w, h * 4 / 3, Math.max(cw, Math.min(MIN_CROP_SIDE, w)));
  const ch = cw * 3 / 4;
  const x = Math.min(Math.max(cx - cw / 2, 0), w - cw);
  const y = Math.min(Math.max(cy - ch / 2, 0), h - ch);
  return [Math.round(x), Math.round(y), Math.round(cw), Math.round(ch)];
}

type GuideTone = "idle" | "ok" | "adjust";

function guideStatus(preview: FramePreview | null, size: [number, number]): { tone: GuideTone; text: string } {
  const idle = { tone: "idle" as const, text: "Keep the eye inside the box" };
  if (!preview || !size[0]) return idle;
  const box = preview.cornea_box;
  if (!box || preview.cornea_found === false) return { tone: "adjust", text: "Eye not found: bring one open eye into the box" };
  const [w, h] = size;
  const g = guideGeometry(size);
  const cx = ((box[0] + box[2]) / 2) * w;
  const cy = ((box[1] + box[3]) / 2) * h;
  const corneaW = (box[2] - box[0]) * w;
  if (Math.abs(cx - g.cx) > g.gw * 0.18 || Math.abs(cy - g.cy) > g.gh * 0.3) return { tone: "adjust", text: "Move the eye to the middle of the box" };
  if (corneaW < g.iris * 2 * 0.55) return { tone: "adjust", text: "Move closer" };
  if (corneaW > g.gw * 0.95) return { tone: "adjust", text: "Move back a little" };
  const blur = preview.quality.issues.find((i) => i.check === "blur" && i.level === "fail");
  if (blur) return { tone: "adjust", text: "Hold still and tap to focus" };
  return { tone: "ok", text: "Eye in place - capture now" };
}

function EyeGuide({ size, tone }: { size: [number, number]; tone: GuideTone }) {
  const [w, h] = size;
  const { cx, cy, gw, gh, iris } = guideGeometry(size);
  const l = cx - gw / 2, r = cx + gw / 2;
  // Two quadratic curves from corner to corner give an almond (eye) shape.
  const almond = `M ${l} ${cy} Q ${cx} ${cy - gh} ${r} ${cy} Q ${cx} ${cy + gh} ${l} ${cy} Z`;
  const color = tone === "ok" ? "#34d399" : tone === "adjust" ? "#fbbf24" : "#ffffff";
  const stroke = Math.max(3, w / 220);
  return (
    <g>
      {/* Dim everything outside the eye shape (even-odd cut-out). */}
      <path d={`M 0 0 H ${w} V ${h} H 0 Z ${almond}`} fill="black" fillOpacity={0.45} fillRule="evenodd" />
      <path d={almond} fill="none" stroke={color} strokeWidth={stroke} strokeDasharray={tone === "ok" ? undefined : `${stroke * 4} ${stroke * 3}`} />
      <circle cx={cx} cy={cy} r={iris} fill="none" stroke={color} strokeOpacity={0.6} strokeWidth={stroke * 0.6} strokeDasharray={`${stroke * 2} ${stroke * 2}`} />
    </g>
  );
}
