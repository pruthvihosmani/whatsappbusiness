import type {
  InternalLanguage,
  LLMProviderId,
  STTProviderId,
  TranslationProviderId,
  TTSProviderId
} from "@indic-voice-eval/shared";

export interface TimedProviderResponse {
  latencyMs: number;
  estimatedCostUsd: number;
  mocked: boolean;
}

export interface LLMRequest {
  prompt: string;
  inputLanguage: "english";
}

export interface LLMResponse extends TimedProviderResponse {
  provider: LLMProviderId;
  text: string;
}

export interface LLMProvider {
  id: LLMProviderId;
  displayName: string;
  generate(request: LLMRequest): Promise<LLMResponse>;
}

export interface TranslationRequest {
  text: string;
  sourceLanguage: "english";
  targetLanguage: InternalLanguage;
}

export interface TranslationResponse extends TimedProviderResponse {
  provider: TranslationProviderId;
  text: string;
}

export interface TranslationProvider {
  id: TranslationProviderId;
  displayName: string;
  translate(request: TranslationRequest): Promise<TranslationResponse>;
}

export interface TTSRequest {
  text: string;
  language: InternalLanguage;
}

export interface TTSResponse extends TimedProviderResponse {
  provider: TTSProviderId;
  bcp47: string;
  text: string;
  playbackMode: "browser-speech-synthesis" | "provider-audio";
  url: string | null;
}

export interface TTSProvider {
  id: TTSProviderId;
  displayName: string;
  synthesize(request: TTSRequest): Promise<TTSResponse>;
}

export interface STTProviderStatus {
  id: STTProviderId;
  displayName: string;
  available: boolean;
  notes: string;
}
