"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useLocalAuth } from "@/lib/local-auth";
import { ashaLogin } from "@/services/asha-api";
import { Button } from "@/components/ui/button";

export default function AshaSignIn() {
  const { startSession, isLoading, user, token } = useLocalAuth();
  const router = useRouter();

  // Already signed in as an ASHA worker: skip the form. replace() keeps this
  // page out of history, so Back from the portal returns to the home page.
  const signedInAsAsha = !isLoading && !!token && user?.role === "asha";
  useEffect(() => {
    if (signedInAsAsha) router.replace("/asha");
  }, [signedInAsAsha, router]);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      startSession(await ashaLogin(email, password));
      router.replace("/asha");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setSubmitting(false);
    }
  };

  if (isLoading) return <p className="text-sm text-muted-foreground">Loading...</p>;

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div>
        <h1 className="text-xl font-semibold">ASHA Worker Login</h1>
        <p className="text-sm text-muted-foreground">Community eye screening for pterygium.</p>
      </div>
      <label className="block">
        <span className="mb-1 block text-xs font-medium text-muted-foreground">Email</span>
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="username" required
          className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
      </label>
      <label className="block">
        <span className="mb-1 block text-xs font-medium text-muted-foreground">Password</span>
        <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required
          className="w-full rounded-lg border border-border bg-background px-3 py-2 text-sm" />
      </label>
      {error && <p role="alert" className="text-xs text-destructive">{error}</p>}
      <Button type="submit" disabled={submitting} className="w-full">{submitting ? "Logging in..." : "Login"}</Button>
      <p className="text-xs text-muted-foreground">
        New ASHA worker? <Link href="/asha-signUp" className="underline">Create an account</Link>
      </p>
      <p className="rounded-lg bg-muted px-3 py-2 text-xs text-muted-foreground">
        Demo account: <code>asha@caresync.local</code> / <code>asha12345</code>
      </p>
    </form>
  );
}
