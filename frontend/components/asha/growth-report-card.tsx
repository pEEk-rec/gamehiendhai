"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, Send } from "lucide-react";
import {
  getGrowthReportHtml, listEyeDoctors, sendGrowthReport, type EyeDoctor, type PatientDetail,
} from "@/services/asha-api";
import { Card, ErrorBanner, formatWhen, inputClass } from "@/components/asha/ui";
import { ReportButtons, reportFilename } from "@/components/asha/report-actions";

// The patient's growth report: every visit for both eyes, first and latest photo
// side by side, and mm over time. The backend saves it after each screening, so
// it is ready to view, download or send to an eye doctor at any time.
export function GrowthReportCard({ p, token, onSent }: { p: PatientDetail; token: string; onSent: () => void }) {
  const [doctors, setDoctors] = useState<EyeDoctor[] | null>(null);
  const [doctorId, setDoctorId] = useState("");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const usable = p.screenings.filter((s) => s.severity !== "retake").length;

  useEffect(() => {
    let cancelled = false;
    listEyeDoctors(token, p.latitude, p.longitude)
      .then((d) => { if (!cancelled) { setDoctors(d); setDoctorId((cur) => cur || d[0]?.id || ""); } })
      .catch(() => { if (!cancelled) setDoctors([]); });
    return () => { cancelled = true; };
  }, [token, p.latitude, p.longitude]);

  const send = async () => {
    setSending(true);
    setError(null);
    setNotice(null);
    try {
      const r = await sendGrowthReport(token, p.id, doctorId || undefined);
      const email = String(r.delivery?.email ?? "");
      setNotice(`Growth report sent to ${r.doctor.name}. It is in their Eye Referrals inbox${email === "sent" ? " and was emailed" : ""}.`);
      onSent();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send the report");
    } finally {
      setSending(false);
    }
  };

  return (
    <Card title="Growth report">
      <p className="text-sm text-muted-foreground">
        Every visit for both eyes, the first and latest photo side by side, and how far the growth has moved in mm.
        Saved automatically after each screening{p.growth_report_at ? ` (last updated ${formatWhen(p.growth_report_at)})` : ""}.
      </p>
      <ErrorBanner message={error} />
      {notice && (
        <p className="mt-3 flex items-center gap-2 rounded-lg border border-success/30 bg-success/5 px-3 py-2 text-sm text-success">
          <CheckCircle2 className="size-4 shrink-0" />{notice}
        </p>
      )}
      {usable === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">Available after the first screening with a usable photo.</p>
      ) : (
        <div className="mt-3 flex flex-wrap items-end gap-3">
          <ReportButtons
            load={() => getGrowthReportHtml(token, p.id)}
            filename={reportFilename("growth-report", p.name, p.village)}
            onError={setError}
          />
          <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
            {doctors && doctors.length > 0 ? (
              <select value={doctorId} onChange={(e) => setDoctorId(e.target.value)} className={`${inputClass} min-w-0 flex-1`} aria-label="Eye doctor">
                {doctors.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.name}{d.clinic_name ? `, ${d.clinic_name}` : ""}{d.distance_km != null ? ` (${d.distance_km} km)` : ""}
                  </option>
                ))}
              </select>
            ) : (
              <span className="text-xs text-muted-foreground">{doctors ? "No eye doctor with a known location." : "Finding eye doctors..."}</span>
            )}
            <button
              type="button"
              onClick={send}
              disabled={sending || !doctorId}
              className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-4 py-2 text-sm font-medium text-primary-foreground disabled:opacity-60"
            >
              <Send className="size-4" />{sending ? "Sending..." : "Send to doctor"}
            </button>
          </div>
        </div>
      )}
    </Card>
  );
}
