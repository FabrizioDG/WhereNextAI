import type { Candidate, WeightConfig } from "./types";

const COMPONENT_KEYS = ["budget", "climate", "interests", "logistics", "context"] as const;

export interface RankedCandidate {
  candidate: Candidate;
  score: number | null;
  coverage: number;
}

export interface ScoreResult {
  score: number | null;
  coverage: number;
}

/** Same rule as the backend: exclude missing components and renormalize the weights. */
export function scoreCandidate(candidate: Candidate, weights: WeightConfig): ScoreResult {
  const components = candidate.component_scores ?? {};
  let availableWeight = 0;
  let totalWeight = 0;
  let weighted = 0;

  for (const key of COMPONENT_KEYS) {
    const weight = weights[key];
    totalWeight += weight;
    const value = components[key];
    if (value !== undefined && weight > 0) {
      availableWeight += weight;
      weighted += weight * value;
    }
  }

  if (availableWeight <= 0 || totalWeight <= 0) {
    return { score: null, coverage: 0 };
  }
  return {
    score: Math.round((weighted / availableWeight) * 10) / 10,
    coverage: Math.round((availableWeight / totalWeight) * 100) / 100,
  };
}

export function rankCandidates(candidates: Candidate[], weights: WeightConfig): RankedCandidate[] {
  return candidates
    .map((candidate) => ({ candidate, ...scoreCandidate(candidate, weights) }))
    .sort((a, b) => {
      if (a.score === null && b.score === null) return 0;
      if (a.score === null) return 1;
      if (b.score === null) return -1;
      if (b.score !== a.score) return b.score - a.score;
      // On a tie, a destination with complete research outranks a provisional one.
      const provisional =
        Number(a.candidate.provisional ?? false) - Number(b.candidate.provisional ?? false);
      if (provisional !== 0) return provisional;
      return (a.candidate.flight?.price ?? 9e9) - (b.candidate.flight?.price ?? 9e9);
    });
}
