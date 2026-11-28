"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { ArrowLeft, Camera, ChevronRight, Pencil, Phone } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { AshaApiError, getPatient, updatePatient, type PatientDetail, type PatientScreening } from "@/services/asha-api";
import { Card, ErrorBanner, GRADE_TEXT, SeverityBadge, formatWhen } from "@/components/asha/ui";
import { PhotoTimeline } from "@/components/asha/photo-timeline";
import { PatientFields, toPatientInput, validatePatient, type PatientFormValue } from "@/components/asha/patient-form";

export default function PatientProfile() {
  const { patientId } = useParams<{ patientId: string }>();
  const { token, logout } = useLocalAuth();
  const [p, setP] = useState<PatientDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [editing, setEditing] = useState<PatientFormValue | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [reload, setReload] = useState(0);

  useEffect(() => {
    let cancelled = false;
    getPatient(token || "", patientId)
      .then((d) => !cancelled && setP(d))
      .catch((err) => {
        if (cancelled) return;
        if (err instanceof AshaApiError && err.status === 401) logout({ logoutParams: { returnTo: "/asha-signIn" } });
        setError(err instanceof Error ? err.message : "Could not load patient");
      });
    return () => {
      cancelled = true;
    };
  }, [token, patientId, logout, reload]);

  const startEdit = () =>
    p &&
    setEditing({
      name: p.name, phone: p.phone || "", age: p.age != null ? String(p.age) : "", sex: p.sex || "",
      village: p.village || "", occupation: p.occupation || "", notes: p.notes || "", latitude: p.latitude, longitude: p.longitude,
    });

  const save = async () => {
    if (!editing) return;
    const fe = validatePatient(editing);
    setErrors(fe);
    if (Object.keys(fe).length) return;
    setSaving(true);
    try {
      await updatePatient(token || "", patientId, toPatientInput(editing));
      setEditing(null);
      setReload((n) => n + 1);
    } catch (err) {
      if (err instanceof AshaApiError) setErrors(err.fieldErrors);
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setSaving(false);
    }
  };

  if (!p) return error ? <ErrorBanner message={error} /> : <p className="text-sm text-muted-foreground">Loading...</p>;

  return (
    <div className="space-y-4">
      <Link href="/asha/patients" className="inline-flex items-center gap-1 text-sm text-muted-foreground"><ArrowLeft className="size-4" />My patients</Link>

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold">{p.name}</h1>
          <p className="text-sm text-muted-foreground">
            {p.age ?? "-"}y &middot; {p.sex || "-"} &middot; {p.village || "-"} &middot; {p.occupation || "-"}
            {p.phone && <> &middot; <a href={`tel:${p.phone}`} className="inline-flex items-center gap-1 underline"><Phone className="size-3" />{p.phone}</a></>}
          </p>
          {p.notes && <p className="mt-1 text-sm">{p.notes}</p>}
        </div>
        <div className="flex gap-2">
          <button onClick={startEdit} className="inline-flex items-center gap-1.5 rounded-lg border border-border px-3 py-2 text-sm"><Pencil className="size-4" />Edit</button>
          <Link href={`/asha/screen?patient=${p.id}`} className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground">
            <Camera className="size-4" />New screening
          </Link>
        </div>
      </div>

      <ErrorBanner message={error} />

      {editing && (
        <Card title="Edit patient">
          <PatientFields value={editing} onChange={setEditing} errors={errors} />
          <div className="mt-3 flex justify-end gap-2">
            <button onClick={() => setEditing(null)} className="rounded-lg border border-border px-4 py-2 text-sm">Cancel</button>
            <button onClick={save} disabled={saving} className="rounded-lg bg-primary px-4 py-2 text-sm text-primary-foreground disabled:opacity-60">{saving ? "Saving..." : "Save"}</button>
          </div>
        </Card>
      )}

      <Card title="Eye progress over time">
        <PhotoTimeline screenings={p.screenings} />
      </Card>

      <div className="grid gap-4 sm:grid-cols-2">
        {(["right", "left"] as const).map((eye) => (
          <EyeStatus key={eye} eye={eye} s={p.latest_by_eye[eye]} patientId={p.id} />
        ))}
      </div>

      <Card title={`Screening history (${p.screenings.length})`}>
        {p.screenings.length === 0 ? (
          <p className="text-sm text-muted-foreground">Not screened yet.</p>
        ) : (
          <ul className="divide-y divide-border">
            {p.screenings.map((s) => (
              <li key={s.id}>
                <Link href={`/asha/screenings/${s.id}`} className="flex items-center gap-3 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium capitalize">{s.eye} eye &middot; {formatWhen(s.created_at)}</p>
                    <p className="truncate text-xs text-muted-foreground">
                      {s.grade ? `Grade ${s.grade}` : "No growth"}{s.encroachment_mm ? ` · ${s.encroachment_mm} mm` : ""}
                      {s.referred_to ? ` · referred to ${s.referred_to} (${s.referral_status?.replace("_", " ")})` : ""}
                    </p>
                  </div>
                  <SeverityBadge severity={s.severity} short />
                  <ChevronRight className="size-4 text-muted-foreground" />
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}

function EyeStatus({ eye, s, patientId }: { eye: "left" | "right"; s?: PatientScreening; patientId: string }) {
  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="flex items-center justify-between">
        <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">{eye} eye</p>
        {s && <SeverityBadge severity={s.severity} short />}
      </div>
      {s ? (
        <>
          <p className="mt-2 text-sm">{s.grade ? `Grade ${s.grade}: ${GRADE_TEXT[s.grade]}` : "No growth seen"}{s.encroachment_mm ? ` (~${s.encroachment_mm} mm)` : ""}</p>
          <p className="mt-1 text-xs text-muted-foreground">Last checked {formatWhen(s.created_at)}</p>
          <Link href={`/asha/screenings/${s.id}`} className="mt-2 inline-block text-xs underline">View result</Link>
        </>
      ) : (
        <>
          <p className="mt-2 text-sm text-muted-foreground">Not screened yet.</p>
          <Link href={`/asha/screen?patient=${patientId}&eye=${eye}`} className="mt-2 inline-block text-xs underline">Screen {eye} eye</Link>
        </>
      )}
    </div>
  );
}
