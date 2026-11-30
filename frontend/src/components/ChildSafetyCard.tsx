import { Sparkles } from "lucide-react";
import { AnalysisResult } from "@/lib/api";

const VERDICT = {
  aman: { text: "Aman untuk anak", cls: "bg-green-500/20 text-green-300" },
  perlu_pendampingan: { text: "Perlu pendampingan", cls: "bg-yellow-500/20 text-yellow-300" },
  tidak_aman: { text: "Tidak aman untuk anak", cls: "bg-red-500/20 text-red-300" },
} as const;

/** Second opinion from the LLM (Gemini structured output). Independent of the classifier. */
export function ChildSafetyCard({ ai }: { ai: AnalysisResult["ai"] }) {
  if (ai.error) {
    return (
      <div className="p-2.5 bg-yt-card rounded-lg border border-yt-border text-xs text-gray-500">
        Analisis LLM tidak tersedia: {ai.error}
      </div>
    );
  }
  if (!ai.child_safety) return null;
  const cs = ai.child_safety;
  const v = VERDICT[cs.verdict];
  return (
    <div className="p-3 bg-yt-card rounded-lg border border-purple-500/30 space-y-2">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Sparkles className="w-4 h-4 text-purple-400" />
          <span className="text-sm font-semibold text-white">Opini LLM</span>
        </div>
        <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${v.cls}`}>{v.text}</span>
      </div>
      <p className="text-xs text-gray-300 leading-relaxed">{cs.reason}</p>
      <p className="text-[11px] text-gray-500">
        Usia disarankan {cs.recommended_min_age}+ · {ai.llm_model}
        {ai.from_cache ? " · cache" : ""}
      </p>
    </div>
  );
}
