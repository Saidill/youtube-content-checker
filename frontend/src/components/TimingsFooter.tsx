const LABELS: Record<string, string> = {
  youtube_metadata: "YouTube API",
  transcript: "Transcript",
  model_inference: "Model",
  llm: "LLM",
};

/** Per-stage latency reported by the backend (`timings_ms`). */
export function TimingsFooter({ timings }: { timings: Record<string, number> }) {
  const fmt = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : `${Math.round(ms)} ms`);
  return (
    <div className="p-2.5 rounded-lg border border-yt-border text-[11px] text-gray-500 font-mono space-y-0.5">
      <p className="text-gray-400">Waktu proses: {fmt(timings.total ?? 0)}</p>
      {Object.entries(LABELS)
        .filter(([k]) => k in timings)
        .map(([k, label]) => (
          <p key={k}>
            {label}: {fmt(timings[k])}
          </p>
        ))}
    </div>
  );
}
