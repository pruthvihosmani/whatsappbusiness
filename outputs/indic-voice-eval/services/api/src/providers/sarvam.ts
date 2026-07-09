import type { TranslationProvider, TranslationRequest, TranslationResponse, TTSProvider, TTSRequest, TTSResponse } from "./types";

const SARVAM_BASE_URL = process.env.SARVAM_BASE_URL ?? "https://api.sarvam.ai";
const SARVAM_TRANSLATE_COST_INR_PER_10K_CHARS = 20;
const SARVAM_TTS_V3_COST_INR_PER_10K_CHARS = 30;
const USD_PER_INR = Number(process.env.USD_PER_INR ?? "0.012");

function getApiKey(): string {
  const apiKey = process.env.SARVAM_API_KEY;

  if (!apiKey) {
    throw new Error("SARVAM_API_KEY is required for the live Sarvam adapter.");
  }

  return apiKey;
}

function estimateSarvamUsd(textLength: number, inrPer10kChars: number): number {
  const inr = (Math.max(textLength, 1) / 10_000) * inrPer10kChars;
  return Number((inr * USD_PER_INR).toFixed(6));
}

async function postSarvam<TResponse>(
  path: string,
  body: Record<string, unknown>
): Promise<TResponse> {
  const response = await fetch(`${SARVAM_BASE_URL}${path}`, {
    method: "POST",
    headers: {
      "api-subscription-key": getApiKey(),
      "Content-Type": "application/json"
    },
    body: JSON.stringify(body)
  });

  const raw = await response.text();
  const parsed = raw ? (JSON.parse(raw) as unknown) : null;

  if (!response.ok) {
    const detail =
      parsed && typeof parsed === "object" && "error" in parsed
        ? JSON.stringify(parsed)
        : raw;
    throw new Error(`Sarvam request failed (${response.status}): ${detail}`);
  }

  return parsed as TResponse;
}

interface SarvamTranslateResponse {
  request_id: string | null;
  translated_text: string;
  source_language_code: string;
}

interface SarvamTTSResponse {
  request_id: string | null;
  audios: string[];
}

export class SarvamTranslationProvider implements TranslationProvider {
  id = "sarvam" as const;
  displayName = "Sarvam";

  async translate(request: TranslationRequest): Promise<TranslationResponse> {
    const startedAt = performance.now();
    const response = await postSarvam<SarvamTranslateResponse>("/translate", {
      input: request.text,
      source_language_code: "en-IN",
      target_language_code: request.targetLanguage.bcp47,
      model: process.env.SARVAM_TRANSLATION_MODEL ?? "sarvam-translate:v1",
      numerals_format: "international"
    });

    return {
      provider: this.id,
      text: response.translated_text,
      latencyMs: Math.round(performance.now() - startedAt),
      estimatedCostUsd: estimateSarvamUsd(
        request.text.length,
        SARVAM_TRANSLATE_COST_INR_PER_10K_CHARS
      ),
      mocked: false
    };
  }
}

export class SarvamTTSProvider implements TTSProvider {
  id = "sarvam" as const;
  displayName = "Sarvam";

  async synthesize(request: TTSRequest): Promise<TTSResponse> {
    const startedAt = performance.now();
    const response = await postSarvam<SarvamTTSResponse>("/text-to-speech", {
      text: request.text,
      target_language_code: request.language.bcp47,
      model: process.env.SARVAM_TTS_MODEL ?? "bulbul:v3",
      speaker: process.env.SARVAM_TTS_SPEAKER ?? "shubh",
      pace: Number(process.env.SARVAM_TTS_PACE ?? "1"),
      speech_sample_rate: Number(process.env.SARVAM_TTS_SAMPLE_RATE ?? "24000"),
      output_audio_codec: "wav"
    });

    const audio = response.audios[0];
    if (!audio) {
      throw new Error("Sarvam TTS did not return audio.");
    }

    return {
      provider: this.id,
      bcp47: request.language.bcp47,
      text: request.text,
      playbackMode: "provider-audio",
      url: `data:audio/wav;base64,${audio}`,
      latencyMs: Math.round(performance.now() - startedAt),
      estimatedCostUsd: estimateSarvamUsd(
        request.text.length,
        SARVAM_TTS_V3_COST_INR_PER_10K_CHARS
      ),
      mocked: false
    };
  }
}
