"use client";

import { useCallback, useEffect, useState } from "react";
import { X } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import {
  getDoctorReferrals,
  getReferralReportHtml,
  getReferralScreening,
  updateDoctorReferral,
  type DoctorReferral,
  type Screening,
} from "@/services/asha-api";
import { ErrorBanner, ScreeningReport, SeverityBadge, formatWhen, inputClass } from "@/components/asha/ui";
import { ReportButtons, reportFilename } from "@/components/asha/report-actions";
import { cn } from "@/lib/utils";

const STATUSES = [
  ["sent", "New"],
  ["acknowledged", "Acknowledged"],
  ["appointment_booked", "Appointment booked"],
  ["seen", "Seen"],
  ["closed", "Closed"],
] as const;

export default function EyeReferralsPage() {
  const { user } = useLocalAuth();
  const doctorId = user?.doctor_id || user?.sub || "";
  const [rows, setRows] = useState<DoctorReferral[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<DoctorReferral | null>(null);
  const [detail, setDetail] = useState<Screening | null>(null);
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  const load = useCallback(async () => {
    if (!doctorId) return;
    try {
      setRows(await getDoctorReferrals(doctorId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load referrals");
    }
  }, [doctorId]);

  useEffect(() => {
    load();
  }, [load]);

  const openReferral = async (r: DoctorReferral) => {
    setOpen(r);
    setDetail(null);
    setNote(r.doctor_note || "");
    try {
      setDetail(await getReferralScreening(doctorId, r.id));
      if (r.status === "sent") {
        await updateDoctorReferral(doctorId, r.id, { status: "acknowledged" });
        load();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load report");
    }
  };

  const save = async (status?: string) => {
    if (!open) return;
    setSaving(true);
    try {
      const updated = await updateDoctorReferral(doctorId, open.id, { status, doctor_note: note });
      setOpen({ ...open, status: updated.status, doctor_note: updated.doctor_note });
      load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save");
    } finally {
      setSaving(false);
    }
  };

  const urgentNew = rows?.filter((r) => r.urgency === "urgent" && r.status === "sent").length ?? 0;

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-semibold">Eye Referrals</h1>
        <p className="text-sm text-muted-foreground">Pterygium screening reports sent by ASHA workers near your clinic.</p>
      </div>

      <ErrorBanner message={error} />

      {urgentNew > 0 && (
        <p className="rounded-lg border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
          {urgentNew} new urgent referral{urgentNew > 1 ? "s" : ""} waiting for review.
        </p>
      )}

      {!rows ? (
        <p className="text-sm text-muted-foreground">Loading...</p>
      ) : rows.length === 0 ? (
        <div className="rounded-xl border border-border bg-card p-12 text-center text-sm text-muted-foreground">
          No referrals yet. Reports appear here when an ASHA worker&apos;s screening finds a high-severity pterygium near you, or when they send one manually.
        </div>
      ) : (
        <div className="overflow-hidden rounded-xl border border-border bg-card">
          <table className="w-full text-sm">
            <thead className="bg-muted/50 text-left text-xs text-muted-foreground">
              <tr>
                <th className="px-4 py-2">Person</th><th>Village</th><th>Severity</th><th>Grade / mm</th><th>Distance</th><th>ASHA</th><th>Received</th><th>Status</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} onClick={() => openReferral(r)} className={cn("cursor-pointer border-t border-border hover:bg-accent/40", r.status === "sent" && "font-medium")}>
                  <td className="px-4 py-2.5">
                    {r.person_name} <span className="text-xs font-normal text-muted-foreground">{r.age ?? "-"}y {r.sex?.charAt(0).toUpperCase()} &middot; {r.eye}</span>
                    {r.urgency === "urgent" && <span className="ml-2 rounded bg-destructive px-1.5 py-0.5 text-[10px] uppercase text-white">urgent</span>}
                    {r.kind === "growth" && <span className="ml-2 rounded bg-primary/15 px-1.5 py-0.5 text-[10px] uppercase text-primary">growth report</span>}
                  </td>
                  <td>{r.village || "-"}</td>
                  <td><SeverityBadge severity={r.severity} short /></td>
                  <td className="tabular-nums">{r.grade ?? "-"} / {r.encroachment_mm ?? "-"}</td>
                  <td className="tabular-nums">{r.distance_km ?? "-"} km</td>
                  <td>{r.worker_name}</td>
                  <td className="text-xs">{formatWhen(r.created_at)}</td>
                  <td className="text-xs capitalize">{r.status.replace("_", " ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {open && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/30" onClick={() => setOpen(null)}>
          <div className="h-full w-full max-w-4xl overflow-y-auto bg-background p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-4 flex items-start justify-between gap-3">
              <div>
                <h2 className="text-xl font-semibold">{open.person_name}</h2>
                <p className="text-sm text-muted-foreground">
                  Referred by ASHA {open.worker_name} {open.worker_phone && <>(<a className="underline" href={`tel:${open.worker_phone}`}>{open.worker_phone}</a>)</>} &middot; patient phone{" "}
                  {open.person_phone ? <a className="underline" href={`tel:${open.person_phone}`}>{open.person_phone}</a> : "-"}
                </p>
              </div>
              <button onClick={() => setOpen(null)} className="rounded-lg p-2 hover:bg-accent" aria-label="Close"><X className="size-5" /></button>
            </div>

            <div className="mb-5 rounded-xl border border-border bg-card p-4">
              <p className="mb-2 text-sm font-medium">
                {open.kind === "growth" ? "Growth report: every visit, both eyes, photos and mm over time" : "Screening report as sent"}
              </p>
              <ReportButtons
                load={() => getReferralReportHtml(doctorId, open.id)}
                filename={reportFilename(open.kind === "growth" ? "growth-report" : "eye-report", open.person_name, open.village)}
                onError={setError}
              />
            </div>

            <div className="mb-5 space-y-3 rounded-xl border border-border bg-card p-4">
              <div className="flex flex-wrap gap-2">
                {STATUSES.map(([v, label]) => (
                  <button
                    key={v}
                    disabled={saving}
                    onClick={() => save(v)}
                    className={cn("rounded-full border px-3 py-1 text-xs", open.status === v ? "border-primary bg-primary text-primary-foreground" : "border-border")}
                  >
                    {label}
                  </button>
                ))}
              </div>
              <textarea
                className={inputClass}
                rows={2}
                placeholder="Note for the ASHA worker (e.g. appointment date, advice)"
                value={note}
                onChange={(e) => setNote(e.target.value)}
              />
              <button onClick={() => save()} disabled={saving} className="rounded-lg bg-primary px-4 py-2 text-sm text-primary-foreground disabled:opacity-60">
                {saving ? "Saving..." : "Save note"}
              </button>
            </div>

            {detail ? <ScreeningReport s={detail} doctorFeedback /> : <p className="text-sm text-muted-foreground">Loading report...</p>}
          </div>
        </div>
      )}
    </div>
  );
}
