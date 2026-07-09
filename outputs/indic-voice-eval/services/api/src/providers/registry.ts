import type {
  LLMProvider,
  STTProviderStatus,
  TranslationProvider,
  TTSProvider
} from "./types";
import { MockLLMProvider } from "./llm/mock";
import { SarvamTranslationProvider, SarvamTTSProvider } from "./sarvam";
import { PlaceholderTranslationProvider } from "./translation/base";
import { PlaceholderTTSProvider } from "./tts/base";

export const llmProviders: Record<string, LLMProvider> = {
  mock: new MockLLMProvider()
};

export const translationProviders: Record<string, TranslationProvider> = {
  sarvam: process.env.SARVAM_API_KEY
    ? new SarvamTranslationProvider()
    : new PlaceholderTranslationProvider("sarvam", "Sarvam", 1.4, 0.002),
  bhashini: new PlaceholderTranslationProvider("bhashini", "Bhashini", 1.8, 0.001),
  ai4bharat: new PlaceholderTranslationProvider(
    "ai4bharat",
    "AI4Bharat IndicTrans2",
    2.1,
    0.0004
  )
};

export const ttsProviders: Record<string, TTSProvider> = {
  sarvam: process.env.SARVAM_API_KEY
    ? new SarvamTTSProvider()
    : new PlaceholderTTSProvider("sarvam", "Sarvam", 1.3, 0.003),
  bhashini: new PlaceholderTTSProvider("bhashini", "Bhashini", 1.7, 0.0015),
  ai4bharat: new PlaceholderTTSProvider("ai4bharat", "AI4Bharat Indic-TTS", 2.2, 0.0006)
};

export const sttProviderStatuses: STTProviderStatus[] = [
  {
    id: "mock",
    displayName: "Mock STT",
    available: true,
    notes: "Text input is prioritized for first cycle; voice input can be wired later."
  },
  {
    id: "sarvam",
    displayName: "Sarvam STT",
    available: false,
    notes: "Adapter placeholder; configure when voice input enters the test loop."
  },
  {
    id: "bhashini",
    displayName: "Bhashini STT",
    available: false,
    notes: "Adapter placeholder; not required for first-cycle English text priority."
  },
  {
    id: "ai4bharat",
    displayName: "AI4Bharat STT",
    available: false,
    notes: "Future self-hosted/local-service option."
  }
];

export function getLLMProvider(id: string): LLMProvider {
  const provider = llmProviders[id];
  if (!provider) {
    throw new Error(`Unsupported LLM provider "${id}".`);
  }
  return provider;
}

export function getTranslationProvider(id: string): TranslationProvider {
  const provider = translationProviders[id];
  if (!provider) {
    throw new Error(`Unsupported translation provider "${id}".`);
  }
  return provider;
}

export function getTTSProvider(id: string): TTSProvider {
  const provider = ttsProviders[id];
  if (!provider) {
    throw new Error(`Unsupported TTS provider "${id}".`);
  }
  return provider;
}
