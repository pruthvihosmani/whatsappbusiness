import {
  EMPTY_QUALITY_SCORES,
  getProviderCombination,
  normalizeLanguage,
  type EvaluationRun
} from "@indic-voice-eval/shared";
import { appendRun } from "./store";
import {
  getLLMProvider,
  getTranslationProvider,
  getTTSProvider
} from "../providers/registry";

export interface RunEvaluationInput {
  prompt: string;
  outputLanguage: string;
  providerCombinationId: string;
  inputMode?: "text" | "voice";
  llmProvider?: "mock";
}

export async function runEvaluation(input: RunEvaluationInput): Promise<EvaluationRun> {
  const prompt = input.prompt.trim();
  if (!prompt) {
    throw new Error("Prompt is required.");
  }

  const outputLanguage = normalizeLanguage(input.outputLanguage);
  const providerCombination = getProviderCombination(input.providerCombinationId);
  const llm = getLLMProvider(input.llmProvider ?? "mock");
  const translation = getTranslationProvider(providerCombination.translationProvider);
  const tts = getTTSProvider(providerCombination.ttsProvider);

  const llmResponse = await llm.generate({
    prompt,
    inputLanguage: "english"
  });
  const translationResponse = await translation.translate({
    text: llmResponse.text,
    sourceLanguage: "english",
    targetLanguage: outputLanguage
  });
  const ttsResponse = await tts.synthesize({
    text: translationResponse.text,
    language: outputLanguage
  });

  const run: EvaluationRun = {
    id: crypto.randomUUID(),
    createdAt: new Date().toISOString(),
    prompt,
    inputMode: input.inputMode ?? "text",
    inputLanguage: "english",
    outputLanguage: outputLanguage.key,
    sttProvider: "mock",
    llmProvider: llmResponse.provider,
    providerCombination,
    baseAnswerText: llmResponse.text,
    regionalText: translationResponse.text,
    audio: {
      provider: ttsResponse.provider,
      text: ttsResponse.text,
      bcp47: ttsResponse.bcp47,
      playbackMode: ttsResponse.playbackMode,
      url: ttsResponse.url,
      mocked: ttsResponse.mocked
    },
    metrics: {
      ...EMPTY_QUALITY_SCORES,
      latencyMs:
        llmResponse.latencyMs + translationResponse.latencyMs + ttsResponse.latencyMs,
      estimatedCostUsd: Number(
        (
          llmResponse.estimatedCostUsd +
          translationResponse.estimatedCostUsd +
          ttsResponse.estimatedCostUsd
        ).toFixed(6)
      ),
      failureRate: 0
    },
    status: "completed",
    errorMessage: null,
    notes:
      "Provider adapters are placeholder/mock by default. Replace adapters with live provider clients after API credentials are configured."
  };

  return appendRun(run);
}
