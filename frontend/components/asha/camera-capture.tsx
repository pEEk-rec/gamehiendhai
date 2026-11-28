"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Camera, RefreshCw, Smartphone, X } from "lucide-react";

// Live camera capture for the eye photo.
//
// On a Mac, a nearby iPhone shows up as an ordinary camera through Continuity
// Camera, so it is listed here like any webcam. We pick it automatically when
// it is connected, and the captured frame goes straight into the screening as a
// File — no saving to disk and re-uploading.

const PHONE_CAMERA = /iphone|ipad|continuity|desk view/i;
const DESK_VIEW = /desk view/i;
// The eye guide box, as a fraction of the frame width. It has the 4:3 shape of the
// close-up photos the model was trained on, so cropping to it makes the eye fill the
// image the model sees instead of being a small part of a face.
const GUIDE_W = 0.6;
const GUIDE_ASPECT = 3 / 4;

/** Centered crop rectangle (in video pixels) matching the on-screen guide box. */
function guideRect(vw: number, vh: number) {
  let w = vw * GUIDE_W;
  let h = w * GUIDE_ASPECT;
  if (h > vh * 0.9) { h = vh * 0.9; w = h / GUIDE_ASPECT; }
  return { x: (vw - w) / 2, y: (vh - h) / 2, w, h };
}

type Props = {
  eye: string;
  onCapture: (file: File) => void;
  onClose: () => void;
};

export function CameraCapture({ eye, onCapture, onClose }: Props) {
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
  const [cropToGuide, setCropToGuide] = useState(true);
  const [dims, setDims] = useState<{ w: number; h: number } | null>(null);
  const ready = !!deviceId && readyId === deviceId;

  const stopStream = useCallback(() => {
    streamRef.current?.getTracks().forEach((t) => t.stop());
    streamRef.current = null;
  }, []);

  // List cameras, preferring a connected iPhone over the built-in webcam.
  const refreshDevices = useCallback(async (keepCurrent: boolean) => {
    const all = await navigator.mediaDevices.enumerateDevices();
    const cams = all.filter((d) => d.kind === "videoinput");
    setDevices(cams);
    setDeviceId((current) => {
      if (keepCurrent && current && cams.some((c) => c.deviceId === current)) return current;
      const phone = cams.find((c) => PHONE_CAMERA.test(c.label) && !DESK_VIEW.test(c.label));
      return (phone || cams[0])?.deviceId || "";
    });
  }, []);

  // First open: ask for permission (labels stay blank until granted), then list.
  useEffect(() => {
    if (!navigator.mediaDevices?.getUserMedia) return;
    let cancelled = false;
    (async () => {
      try {
        const probe = await navigator.mediaDevices.getUserMedia({ video: true });
        probe.getTracks().forEach((t) => t.stop());
        if (!cancelled) await refreshDevices(false);
      } catch (e) {
        if (!cancelled) setError(describeError(e));
      }
    })();
    // An iPhone that connects after the dialog opened appears here.
    const onChange = () => { refreshDevices(true).catch(() => {}); };
    navigator.mediaDevices.addEventListener?.("devicechange", onChange);
    return () => {
      cancelled = true;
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

  const capture = () => {
    const video = videoRef.current;
    if (!video || !video.videoWidth) return;
    const vw = video.videoWidth, vh = video.videoHeight;
    const r = cropToGuide ? guideRect(vw, vh) : { x: 0, y: 0, w: vw, h: vh };
    const canvas = document.createElement("canvas");
    canvas.width = Math.round(r.w);
    canvas.height = Math.round(r.h);
    canvas.getContext("2d")?.drawImage(video, r.x, r.y, r.w, r.h, 0, 0, canvas.width, canvas.height);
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

      {devices.length > 1 && (
        <select
          className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm"
          value={deviceId}
          onChange={(e) => setDeviceId(e.target.value)}
        >
          {devices.map((d, i) => (
            <option key={d.deviceId} value={d.deviceId}>{d.label || `Camera ${i + 1}`}</option>
          ))}
        </select>
      )}

      {error ? (
        <p className="rounded-lg bg-destructive/10 p-3 text-sm text-destructive">{error}</p>
      ) : (
        <div className="relative overflow-hidden rounded-lg bg-black">
          <video
            ref={videoRef}
            autoPlay
            playsInline
            muted
            onLoadedMetadata={(e) => {
              setDims({ w: e.currentTarget.videoWidth, h: e.currentTarget.videoHeight });
              setReadyId(deviceId);
            }}
            className="max-h-80 w-full object-contain"
          />
          {ready && cropToGuide && dims && <GuideBox vw={dims.w} vh={dims.h} />}
          {!ready && <p className="absolute inset-0 grid place-items-center text-sm text-white/70">Starting camera…</p>}
        </div>
      )}

      {!hasPhone && !error && (
        <p className="text-xs text-muted-foreground">
          To use an iPhone: keep it near the Mac, signed in to the same Apple ID with Wi-Fi and Bluetooth on (or plug it in by cable). It will appear in the camera list above.
          {" "}
          <button type="button" onClick={() => refreshDevices(true)} className="inline-flex items-center gap-1 underline">
            <RefreshCw className="size-3" /> Refresh
          </button>
        </p>
      )}

      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        <input type="checkbox" checked={cropToGuide} onChange={(e) => setCropToGuide(e.target.checked)} className="accent-primary" />
        Crop to the eye box (recommended: fill the box with one open eye)
      </label>

      <button
        type="button"
        onClick={capture}
        disabled={!ready || !!error}
        className="w-full rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-40"
      >
        Capture {eye} eye
      </button>
    </div>
  );
}

// Draws the guide box over the video at the same place guideRect() crops. The video
// is object-contain, so we offset for the letterbox bars.
function GuideBox({ vw, vh }: { vw: number; vh: number }) {
  if (!vw || !vh) return null;
  const r = guideRect(vw, vh);
  return (
    <svg viewBox={`0 0 ${vw} ${vh}`} preserveAspectRatio="xMidYMid meet" className="pointer-events-none absolute inset-0 size-full">
      <defs>
        <mask id="eye-guide">
          <rect width={vw} height={vh} fill="white" />
          <rect x={r.x} y={r.y} width={r.w} height={r.h} rx={r.h * 0.08} fill="black" />
        </mask>
      </defs>
      <rect width={vw} height={vh} fill="black" fillOpacity={0.45} mask="url(#eye-guide)" />
      <rect x={r.x} y={r.y} width={r.w} height={r.h} rx={r.h * 0.08} fill="none" stroke="white" strokeWidth={vw / 300} strokeDasharray={`${vw / 60} ${vw / 90}`} />
      <text x={vw / 2} y={r.y - vh * 0.03} textAnchor="middle" fill="white" fontSize={vh * 0.045}>Fit one eye inside the box</text>
    </svg>
  );
}

function describeError(e: unknown): string {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError") return "Camera access was blocked. Allow the camera in the browser's address bar, then try again.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "No camera found. Connect the iPhone or a webcam and press Refresh.";
  if (name === "NotReadableError") return "The camera is in use by another app (FaceTime, Zoom…). Close it and try again.";
  return "Could not open the camera.";
}
