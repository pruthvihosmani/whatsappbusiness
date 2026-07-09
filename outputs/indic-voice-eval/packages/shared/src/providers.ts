export type STTProviderId = "mock" | "sarvam" | "bhashini" | "ai4bharat";
export type TranslationProviderId = "sarvam" | "bhashini" | "ai4bharat";
export type TTSProviderId = "sarvam" | "bhashini" | "ai4bharat";
export type LLMProviderId = "mock" | "openai" | "sarvam" | "local";

export interface ProviderCombination {
  id: string;
  label: string;
  translationProvider: TranslationProviderId;
  ttsProvider: TTSProviderId;
}

export const PROVIDER_COMBINATIONS: readonly ProviderCombination[] = Object.freeze([
  {
    id: "sarvam-translation__sarvam-tts",
    label: "Sarvam translation + Sarvam TTS",
    translationProvider: "sarvam",
    ttsProvider: "sarvam"
  },
  {
    id: "bhashini-translation__bhashini-tts",
    label: "Bhashini translation + Bhashini TTS",
    translationProvider: "bhashini",
    ttsProvider: "bhashini"
  },
  {
    id: "ai4bharat-translation__ai4bharat-tts",
    label: "AI4Bharat IndicTrans2 translation + AI4Bharat TTS",
    translationProvider: "ai4bharat",
    ttsProvider: "ai4bharat"
  },
  {
    id: "ai4bharat-translation__sarvam-tts",
    label: "AI4Bharat translation + Sarvam TTS",
    translationProvider: "ai4bharat",
    ttsProvider: "sarvam"
  },
  {
    id: "sarvam-translation__ai4bharat-tts",
    label: "Sarvam translation + AI4Bharat TTS",
    translationProvider: "sarvam",
    ttsProvider: "ai4bharat"
  },
  {
    id: "bhashini-translation__sarvam-tts",
    label: "Bhashini translation + Sarvam TTS",
    translationProvider: "bhashini",
    ttsProvider: "sarvam"
  }
]);

export function getProviderCombination(id: string): ProviderCombination {
  const match = PROVIDER_COMBINATIONS.find((combination) => combination.id === id);

  if (!match) {
    throw new Error(`Unsupported provider combination "${id}".`);
  }

  return match;
}
