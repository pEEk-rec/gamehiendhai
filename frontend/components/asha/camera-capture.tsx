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
    const canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d")?.drawImage(video, 0, 0, canvas.width, canvas.height);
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
            onLoadedMetadata={() => setReadyId(deviceId)}
            className="max-h-80 w-full object-contain"
          />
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

function describeError(e: unknown): string {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError") return "Camera access was blocked. Allow the camera in the browser's address bar, then try again.";
  if (name === "NotFoundError" || name === "OverconstrainedError") return "No camera found. Connect the iPhone or a webcam and press Refresh.";
  if (name === "NotReadableError") return "The camera is in use by another app (FaceTime, Zoom…). Close it and try again.";
  return "Could not open the camera.";
}
