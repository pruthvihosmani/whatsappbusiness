import {
  DECISION_TEMPLATE,
  LANGUAGE_MAP,
  PROVIDER_COMBINATIONS,
  SUPPORTED_LANGUAGE_KEYS,
  type DecisionSummary,
  type EvaluationRun,
  type LanguageKey
} from "@indic-voice-eval/shared";

function average(values: number[]): number | null {
  if (values.length === 0) {
    return null;
  }
  return values.reduce((sum, value) => sum + value, 0) / values.length;
}

function qualityScore(run: EvaluationRun): number | null {
  const values = [
    run.metrics.translationAccuracy,
    run.metrics.voiceNaturalness,
    run.metrics.pronunciationQuality,
    run.metrics.humanQualityScore
  ].filter((value): value is number => typeof value === "number");

  return average(values);
}

function ttsQualityScore(run: EvaluationRun): number | null {
  const values = [
    run.metrics.voiceNaturalness,
    run.metrics.pronunciationQuality
  ].filter((value): value is number => typeof value === "number");

  return average(values);
}

function labelForCombination(id: string): string {
  return PROVIDER_COMBINATIONS.find((combination) => combination.id === id)?.label ?? id;
}

function bestByAverage(
  runs: EvaluationRun[],
  keyFactory: (run: EvaluationRun) => string,
  valueFactory: (run: EvaluationRun) => number | null,
  direction: "highest" | "lowest"
): string {
  const grouped = new Map<string, number[]>();

  for (const run of runs) {
    const value = valueFactory(run);
    if (value === null) {
      continue;
    }
    const key = keyFactory(run);
    grouped.set(key, [...(grouped.get(key) ?? []), value]);
  }

  const ranked = [...grouped.entries()]
    .map(([key, values]) => ({ key, value: average(values) ?? 0 }))
    .sort((a, b) => (direction === "highest" ? b.value - a.value : a.value - b.value));

  return ranked[0]?.key ?? "Pending scored evaluation data";
}

export function buildDecisionSummary(runs: EvaluationRun[]): DecisionSummary {
  const summary: DecisionSummary = structuredClone(DECISION_TEMPLATE);

  for (const language of SUPPORTED_LANGUAGE_KEYS) {
    const languageRuns = runs.filter(
      (run) => run.outputLanguage === language && run.status === "completed"
    );

    summary[language] = {
      bestQualityProvider: labelForCombination(
        bestByAverage(
          languageRuns,
          (run) => run.providerCombination.id,
          qualityScore,
          "highest"
        )
      ),
      bestLowCostProvider: labelForCombination(
        bestByAverage(
          languageRuns,
          (run) => run.providerCombination.id,
          (run) => run.metrics.estimatedCostUsd,
          "lowest"
        )
      ),
      bestTtsProvider: bestByAverage(
        languageRuns,
        (run) => run.providerCombination.ttsProvider,
        ttsQualityScore,
        "highest"
      ),
      bestTranslationProvider: bestByAverage(
        languageRuns,
        (run) => run.providerCombination.translationProvider,
        (run) => run.metrics.translationAccuracy,
        "highest"
      ),
      recommendedProductionStack:
        languageRuns.length === 0
          ? `Pending ${LANGUAGE_MAP[language].displayName} evaluation data`
          : labelForCombination(
              bestByAverage(
                languageRuns,
                (run) => run.providerCombination.id,
                qualityScore,
                "highest"
              )
            )
    };
  }

  return summary;
}

export function assertLanguageWiseDecision(summary: DecisionSummary): Record<LanguageKey, string> {
  return Object.fromEntries(
    SUPPORTED_LANGUAGE_KEYS.map((language) => [
      language,
      summary[language].recommendedProductionStack
    ])
  ) as Record<LanguageKey, string>;
}
