"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { useParams } from "next/navigation";
import { ArrowLeft, CheckCircle2, Printer, Send } from "lucide-react";
import { useLocalAuth } from "@/lib/local-auth";
import { AshaApiError, getScreening, getScreeningReportHtml, referScreening, type Screening } from "@/services/asha-api";
import { ReportButtons, reportFilename } from "@/components/asha/report-actions";
import { Card, DoctorCard, ErrorBanner, ScreeningReport, formatWhen } from "@/components/asha/ui";
import { AshaVoiceAgent, languageForState } from "@/components/asha/voice-agent";

export default function ScreeningDetail() {
  const { screeningId } = useParams<{ screeningId: string }>();
  const { token, user, logout } = useLocalAuth();
  const [s, setS] = useState<Screening | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setS(await getScreening(token || "", screeningId));
    } catch (err) {
      if (err instanceof AshaApiError && err.status === 401) logout({ logoutParams: { returnTo: "/asha-signIn" } });
      setError(err instanceof Error ? err.message : "Could not load");
    }
  }, [token, screeningId, logout]);

  useEffect(() => {
    load();
  }, [load]);

  const send = async (doctorId: string) => {
    setSending(doctorId);
    setError(null);
    try {
      const ref = await referScreening(token || "", screeningId, doctorId);
      setNotice(`Report sent to ${ref.doctor.name}. Email: ${String(ref.delivery?.email ?? "n/a")}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not send");
    } finally {
      setSending(null);
    }
  };

  if (!s) return error ? <ErrorBanner message={error} /> : <p className="text-sm text-muted-foreground">Loading report...</p>;

  const referredIds = new Set(s.referrals.map((r) => r.doctor_id));
  const canRefer = s.severity !== "retake" && s.severity !== "none";

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2 print:hidden">
        <Link href="/asha/screenings" className="inline-flex items-center gap-1 text-sm text-muted-foreground"><ArrowLeft className="size-4" />Screenings</Link>
        <div className="flex flex-wrap gap-2">
          <ReportButtons
            load={() => getScreeningReportHtml(token || "", screeningId)}
            filename={reportFilename("eye-report", s.person_name, s.eye, s.created_at.slice(0, 10))}
            onError={setError}
          />
          {s.severity === "retake" && (
            <Link href="/asha/screen" className="rounded-lg bg-primary px-4 py-2 text-sm text-primary-foreground">Retake photo</Link>
          )}
          <button onClick={() => window.print()} className="inline-flex items-center gap-2 rounded-lg border border-border px-4 py-2 text-sm">
            <Printer className="size-4" />Print / save PDF
          </button>
        </div>
      </div>

      <div>
        <h1 className="text-2xl font-semibold">Screening report: {s.person_name}</h1>
        <p className="text-sm text-muted-foreground">Pterygium screening &middot; {s.eye} eye &middot; {formatWhen(s.created_at)}</p>
      </div>

      <ErrorBanner message={error} />
      {notice && <p className="flex items-center gap-2 rounded-lg border border-success/30 bg-success/5 px-4 py-3 text-sm text-success"><CheckCircle2 className="size-4" />{notice}</p>}

      <ScreeningReport
        s={s}
        footer={
          <>
          <AshaVoiceAgent token={token || ""} screeningId={screeningId} defaultLanguage={languageForState(user?.state)} />
          <Card title="Referral to eye doctor">
            {s.referrals.length > 0 && (
              <ul className="mb-4 space-y-2">
                {s.referrals.map((r) => (
                  <li key={r.id} className="rounded-lg border border-success/30 bg-success/5 p-3 text-sm">
                    <p className="font-medium">
                      {r.trigger === "auto" ? "Automatically sent" : "Sent"} to {r.doctor_name} ({r.distance_km ?? "-"} km) &middot;{" "}
                      <span className="uppercase">{r.urgency}</span>
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {r.clinic_name}, {r.address} {r.contact_phone && <>&middot; <a className="underline" href={`tel:${r.contact_phone}`}>{r.contact_phone}</a></>}
                    </p>
                    <p className="mt-1 text-xs">
                      Status: <b>{r.status.replace("_", " ")}</b> &middot; sent {formatWhen(r.created_at)} &middot; email {String(r.delivery?.email ?? "-")}
                    </p>
                    {r.doctor_note && <p className="mt-1 text-xs">Doctor&apos;s note: {r.doctor_note}</p>}
                  </li>
                ))}
              </ul>
            )}
            {!canRefer ? (
              <p className="text-sm text-muted-foreground">No referral needed for this result.</p>
            ) : (
              <div className="space-y-2 print:hidden">
                <p className="text-xs text-muted-foreground">Nearest eye doctors{s.image_result?.location_source ? ` (location from ${s.image_result.location_source.replace("_", " ")})` : ""}:</p>
                {s.nearby_doctors.map((d) => (
                  <DoctorCard
                    key={d.id}
                    doctor={d}
                    action={
                      referredIds.has(d.id) ? (
                        <span className="text-xs text-success">Report sent</span>
                      ) : (
                        <button
                          onClick={() => send(d.id)}
                          disabled={!!sending}
                          className="inline-flex items-center gap-1.5 rounded-lg bg-primary px-3 py-2 text-xs font-medium text-primary-foreground disabled:opacity-60"
                        >
                          <Send className="size-3.5" />{sending === d.id ? "Sending..." : "Send report"}
                        </button>
                      )
                    }
                  />
                ))}
              </div>
            )}
          </Card>
          </>
        }
      />
    </div>
  );
}
