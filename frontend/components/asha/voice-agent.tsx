"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown, Loader2, Play, Square, Volume2 } from "lucide-react";
import { getVoiceSummary, type VoiceSummary } from "@/services/asha-api";
import { cn } from "@/lib/utils";

// A short spoken explanation of the result in the person's own language
// (Sarvam AI voice, or the phone's built-in speech when Sarvam isn't set up).
// Nothing is fetched until the worker presses Play, and each language is fetched once.

const LANGUAGES: { code: string; name: string; native: string }[] = [
  { code: "kn-IN", name: "Kannada", native: "ಕನ್ನಡ" },
  { code: "hi-IN", name: "Hindi", native: "हिंदी" },
  { code: "ta-IN", name: "Tamil", native: "தமிழ்" },
  { code: "te-IN", name: "Telugu", native: "తెలుగు" },
  { code: "mr-IN", name: "Marathi", native: "मराठी" },
  { code: "bn-IN", name: "Bengali", native: "বাংলা" },
  { code: "gu-IN", name: "Gujarati", native: "ગુજરાતી" },
  { code: "ml-IN", name: "Malayalam", native: "മലയാളം" },
  { code: "pa-IN", name: "Punjabi", native: "ਪੰਜਾਬੀ" },
  { code: "od-IN", name: "Odia", native: "ଓଡ଼ିଆ" },
  { code: "en-IN", name: "English", native: "English" },
];

const STATE_LANGUAGE: [RegExp, string][] = [
  [/karnataka/, "kn-IN"], [/tamil/, "ta-IN"], [/telangana|andhra/, "te-IN"], [/maharashtra/, "mr-IN"],
  [/bengal/, "bn-IN"], [/gujarat/, "gu-IN"], [/kerala/, "ml-IN"], [/punjab/, "pa-IN"], [/odisha|orissa/, "od-IN"],
  [/uttar|bihar|madhya|rajasthan|haryana|delhi|jharkhand|chhattisgarh|himachal|uttarakhand/, "hi-IN"],
];

/** The main language of the worker's state, Hindi when unknown. */
export function languageForState(state?: string | null): string {
  const s = (state || "").toLowerCase();
  return STATE_LANGUAGE.find(([re]) => re.test(s))?.[1] ?? "hi-IN";
}

export function AshaVoiceAgent({ token, screeningId, defaultLanguage = "hi-IN" }: { token: string; screeningId: string; defaultLanguage?: string }) {
  const [lang, setLang] = useState(defaultLanguage);
  const [cache, setCache] = useState<Record<string, VoiceSummary>>({});
  const [loading, setLoading] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [showText, setShowText] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const data = cache[lang];

  const stop = () => {
    audioRef.current?.pause();
    if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
    setPlaying(false);
  };

  useEffect(() => stop, []);

  const load = async (): Promise<VoiceSummary | null> => {
    if (cache[lang]) return cache[lang];
    setLoading(true);
    setError(null);
    try {
      const res = await getVoiceSummary(token, screeningId, lang);
      setCache((c) => ({ ...c, [lang]: res }));
      return res;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load the explanation");
      return null;
    } finally {
      setLoading(false);
    }
  };

  const speak = (text: string) => {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) {
      setError("This device cannot speak; read the text instead.");
      setShowText(true);
      return;
    }
    window.speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang;
    const voice = window.speechSynthesis.getVoices().find((v) => v.lang.toLowerCase().startsWith(lang.split("-")[0]));
    if (voice) u.voice = voice;
    u.onend = u.onerror = () => setPlaying(false);
    setPlaying(true);
    window.speechSynthesis.speak(u);
  };

  const play = async () => {
    if (playing) return stop();
    const d = await load();
    if (!d) return;
    if (!d.audio_base64) return speak(d.full_script);
    const audio = (audioRef.current ??= new Audio());
    audio.src = d.audio_base64;
    audio.onended = () => setPlaying(false);
    audio.onerror = () => speak(d.full_script);
    setPlaying(true);
    audio.play().catch(() => speak(d.full_script));
  };

  const toggleText = async () => {
    if (!showText && !(await load())) return;
    setShowText((v) => !v);
  };

  return (
    <section className="rounded-xl border border-border bg-card p-3 print:hidden" aria-label="Explain the result aloud">
      <div className="flex flex-wrap items-center gap-2">
        <Volume2 className="size-4 text-primary" />
        <p className="mr-auto text-sm font-medium">Explain to the patient</p>
        <select
          value={lang}
          onChange={(e) => { stop(); setLang(e.target.value); }}
          aria-label="Language"
          className="rounded-lg border border-border bg-background px-2 py-1.5 text-xs"
        >
          {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.native} ({l.name})</option>)}
        </select>
        <button
          type="button"
          onClick={play}
          disabled={loading}
          className={cn("inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium text-primary-foreground disabled:opacity-60",
            playing ? "bg-amber-600" : "bg-primary")}
        >
          {loading ? <Loader2 className="size-3.5 animate-spin" /> : playing ? <Square className="size-3.5" /> : <Play className="size-3.5" />}
          {playing ? "Stop" : "Play"}
        </button>
        <button type="button" onClick={toggleText} disabled={loading} className="inline-flex items-center gap-1 rounded-lg border border-border px-2.5 py-1.5 text-xs">
          Text <ChevronDown className={cn("size-3 transition-transform", showText && "rotate-180")} />
        </button>
      </div>
      {error && <p className="mt-2 text-xs text-destructive">{error}</p>}
      {showText && data && (
        <dl className="mt-3 space-y-1.5 text-sm">
          <div><dt className="inline font-medium">Result: </dt><dd className="inline">{data.condition}</dd></div>
          <div><dt className="inline font-medium">Care: </dt><dd className="inline text-muted-foreground">{data.remedies}</dd></div>
          <div><dt className="inline font-medium">Next: </dt><dd className="inline">{data.next_stage}</dd></div>
          {data.provider !== "sarvam_ai" && <p className="text-[11px] text-muted-foreground">Using the device voice (Sarvam AI voice is not set up on the server).</p>}
        </dl>
      )}
    </section>
  );
}
