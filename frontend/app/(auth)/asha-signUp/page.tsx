"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { MapPin } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { AshaApiError, ashaRegister } from "@/services/asha-api";
import { Button } from "@/components/ui/button";

const inputClass = "w-full rounded-lg border border-border bg-background px-3 py-2 text-sm aria-invalid:border-destructive";

export default function AshaSignUp() {
  const { startSession } = useLocalAuth();
  const router = useRouter();
  const [form, setForm] = useState({ name: "", email: "", password: "", phone: "", village: "", district: "", state: "" });
  const [coords, setCoords] = useState<{ latitude: number; longitude: number } | null>(null);
  const [locating, setLocating] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm((f) => ({ ...f, [k]: e.target.value }));

  const useGps = () => {
    if (!navigator.geolocation) return setError("Location is not available on this device");
    setLocating(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setCoords({ latitude: pos.coords.latitude, longitude: pos.coords.longitude });
        setLocating(false);
      },
      () => {
        setError("Could not get location. Type your village instead.");
        setLocating(false);
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setFieldErrors({});
    try {
      startSession(await ashaRegister({ ...form, ...(coords || {}) }));
      router.replace("/asha");
    } catch (err) {
      if (err instanceof AshaApiError) setFieldErrors(err.fieldErrors);
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setSubmitting(false);
    }
  };

  const field = (k: keyof typeof form, label: string, type = "text", required = false) => (
    <label className="block">
      <span className="mb-1 block text-xs font-medium text-muted-foreground">{label}{required && " *"}</span>
      <input type={type} value={form[k]} onChange={set(k)} required={required} aria-invalid={!!fieldErrors[k]} className={inputClass} />
      {fieldErrors[k] && <span className="text-xs text-destructive">{fieldErrors[k]}</span>}
    </label>
  );

  return (
    <form onSubmit={submit} className="space-y-3">
      <div>
        <h1 className="text-xl font-semibold">ASHA Worker Registration</h1>
        <p className="text-sm text-muted-foreground">Your location is used to find the nearest eye doctor for referrals.</p>
      </div>
      {field("name", "Full name", "text", true)}
      {field("email", "Email", "email", true)}
      {field("password", "Password (8+ characters)", "password", true)}
      {field("phone", "Mobile number", "tel")}
      <div className="grid grid-cols-2 gap-3">
        {field("village", "Village / area")}
        {field("district", "District")}
      </div>
      {field("state", "State")}
      <button type="button" onClick={useGps} className="flex items-center gap-2 text-xs text-primary underline">
        <MapPin className="size-3.5" />
        {coords ? `Location set (${coords.latitude.toFixed(3)}, ${coords.longitude.toFixed(3)})` : locating ? "Getting location..." : "Use my current location"}
      </button>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      <Button type="submit" disabled={submitting} className="w-full">{submitting ? "Creating account..." : "Create account"}</Button>
      <p className="text-xs text-muted-foreground">
        Already registered? <Link href="/asha-signIn" className="underline">ASHA login</Link>
      </p>
    </form>
  );
}
