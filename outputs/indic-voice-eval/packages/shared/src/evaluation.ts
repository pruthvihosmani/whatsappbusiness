import type { LanguageKey } from "./languages";
import type {
  LLMProviderId,
  ProviderCombination,
  STTProviderId
} from "./providers";

export const QUALITY_SCORE_FIELDS = Object.freeze([
  "translationAccuracy",
  "voiceNaturalness",
  "pronunciationQuality",
  "properNounHandling",
  "numberHandling",
  "currencyHandling",
  "dateHandling",
  "codeMixedEnglishHandling",
  "humanQualityScore"
] as const);

export type QualityScoreField = (typeof QUALITY_SCORE_FIELDS)[number];
export type NullableScore = number | null;

export type QualityScores = Record<QualityScoreField, NullableScore>;

export interface EvaluationMetrics extends QualityScores {
  latencyMs: number;
  estimatedCostUsd: number;
  failureRate: number;
}

export interface EvaluationRun {
  id: string;
  createdAt: string;
  prompt: string;
  inputMode: "text" | "voice";
  inputLanguage: "english";
  outputLanguage: LanguageKey;
  sttProvider: STTProviderId;
  llmProvider: LLMProviderId;
  providerCombination: ProviderCombination;
  baseAnswerText: string;
  regionalText: string;
  audio: {
    provider: string;
    text: string;
    bcp47: string;
    playbackMode: "browser-speech-synthesis" | "provider-audio";
    url: string | null;
    mocked: boolean;
  };
  metrics: EvaluationMetrics;
  status: "completed" | "failed";
  errorMessage: string | null;
  notes: string;
}

export type DecisionCategory =
  | "bestQualityProvider"
  | "bestLowCostProvider"
  | "bestTtsProvider"
  | "bestTranslationProvider"
  | "recommendedProductionStack";

export type DecisionSummary = Record<LanguageKey, Record<DecisionCategory, string>>;

export const EMPTY_QUALITY_SCORES: QualityScores = Object.freeze({
  translationAccuracy: null,
  voiceNaturalness: null,
  pronunciationQuality: null,
  properNounHandling: null,
  numberHandling: null,
  currencyHandling: null,
  dateHandling: null,
  codeMixedEnglishHandling: null,
  humanQualityScore: null
});

export const DECISION_TEMPLATE: DecisionSummary = Object.freeze({
  hindi: {
    bestQualityProvider: "",
    bestLowCostProvider: "",
    bestTtsProvider: "",
    bestTranslationProvider: "",
    recommendedProductionStack: ""
  },
  kannada: {
    bestQualityProvider: "",
    bestLowCostProvider: "",
    bestTtsProvider: "",
    bestTranslationProvider: "",
    recommendedProductionStack: ""
  },
  telugu: {
    bestQualityProvider: "",
    bestLowCostProvider: "",
    bestTtsProvider: "",
    bestTranslationProvider: "",
    recommendedProductionStack: ""
  },
  tamil: {
    bestQualityProvider: "",
    bestLowCostProvider: "",
    bestTtsProvider: "",
    bestTranslationProvider: "",
    recommendedProductionStack: ""
  }
});
