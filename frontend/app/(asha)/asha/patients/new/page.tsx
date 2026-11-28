"use client";

import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { useLocalAuth } from "@/lib/local-auth";
import { AshaApiError, createPatient } from "@/services/asha-api";
import { Card, ErrorBanner } from "@/components/asha/ui";
import { PatientFields, emptyPatient, toPatientInput, validatePatient } from "@/components/asha/patient-form";

export default function NewPatientPage() {
  const { token, user, logout } = useLocalAuth();
  const router = useRouter();
  const [value, setValue] = useState(() => emptyPatient(user?.village || ""));
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [duplicateId, setDuplicateId] = useState<string | null>(null);
  const [saving, setSaving] = useState<"" | "save" | "screen">("");

  const submit = async (then: "save" | "screen") => {
    const fe = validatePatient(value);
    setErrors(fe);
    if (Object.keys(fe).length) return;
    setSaving(then);
    setError(null);
    setDuplicateId(null);
    try {
      const p = await createPatient(token || "", toPatientInput(value));
      router.push(then === "screen" ? `/asha/screen?patient=${p.id}` : `/asha/patients/${p.id}`);
    } catch (err) {
      if (err instanceof AshaApiError) {
        if (err.status === 401) logout({ logoutParams: { returnTo: "/asha-signIn" } });
        if (err.status === 409) setDuplicateId(err.fieldErrors.existing_patient_id || null);
        else setErrors(err.fieldErrors);
      }
      setError(err instanceof Error ? err.message : "Could not save");
      setSaving("");
    }
  };

  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <div>
        <h1 className="text-2xl font-semibold">Register patient</h1>
        <p className="text-sm text-muted-foreground">They will appear in your patient list, and every screening is saved to their record.</p>
      </div>
      <ErrorBanner message={error} />
      {duplicateId && (
        <p className="text-sm">
          <Link href={`/asha/patients/${duplicateId}`} className="underline">Open the existing patient</Link> instead.
        </p>
      )}
      <Card>
        <PatientFields value={value} onChange={setValue} errors={errors} />
      </Card>
      <div className="flex flex-wrap justify-end gap-2">
        <button type="button" onClick={() => submit("save")} disabled={!!saving} className="rounded-lg border border-border px-4 py-2.5 text-sm disabled:opacity-60">
          {saving === "save" ? "Saving..." : "Save patient"}
        </button>
        <button type="button" onClick={() => submit("screen")} disabled={!!saving} className="rounded-lg bg-primary px-4 py-2.5 text-sm font-medium text-primary-foreground disabled:opacity-60">
          {saving === "screen" ? "Saving..." : "Save & screen now"}
        </button>
      </div>
    </div>
  );
}
