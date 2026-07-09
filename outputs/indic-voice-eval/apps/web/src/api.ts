import type {
  DecisionSummary,
  EvaluationRun,
  LanguageConfig,
  LanguageKey,
  ProviderCombination
} from "@indic-voice-eval/shared";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8787";

export interface LanguagesResponse {
  supportedLanguageKeys: LanguageKey[];
  languages: Record<LanguageKey, LanguageConfig>;
  risks: Record<LanguageKey, string[]>;
  firstCycleOnly: boolean;
}

export interface ProvidersResponse {
  providerCombinations: ProviderCombination[];
}

export interface TestCase {
  id: string;
  title: string;
  category: string;
  prompt: string;
  tags: string[];
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers ?? {})
    },
    ...init
  });

  if (!response.ok) {
    const error = (await response.json().catch(() => null)) as { error?: string } | null;
    throw new Error(error?.error ?? `Request failed: ${response.status}`);
  }

  return response.json() as Promise<T>;
}

export const api = {
  baseUrl: API_BASE_URL,
  getLanguages: () => requestJson<LanguagesResponse>("/api/languages"),
  getProviders: () => requestJson<ProvidersResponse>("/api/providers"),
  getRuns: () => requestJson<EvaluationRun[]>("/api/evaluations"),
  getDecisionSummary: () =>
    requestJson<DecisionSummary>("/api/evaluations/decision-summary"),
  getTestCases: () => requestJson<TestCase[]>("/api/test-cases"),
  runEvaluation: (payload: {
    prompt: string;
    outputLanguage: LanguageKey;
    providerCombinationId: string;
  }) =>
    requestJson<EvaluationRun>("/api/evaluations/run", {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  runMatrix: (payload: {
    prompt: string;
    providerCombinationId: string;
    runAllProviderCombinations?: boolean;
  }) =>
    requestJson<EvaluationRun[]>("/api/evaluations/matrix", {
      method: "POST",
      body: JSON.stringify(payload)
    }),
  updateScores: (
    id: string,
    payload: Partial<EvaluationRun["metrics"]> & { notes?: string }
  ) =>
    requestJson<EvaluationRun>(`/api/evaluations/${id}/scores`, {
      method: "PATCH",
      body: JSON.stringify(payload)
    }),
  exportCsvUrl: () => `${API_BASE_URL}/api/evaluations/export.csv`
};
