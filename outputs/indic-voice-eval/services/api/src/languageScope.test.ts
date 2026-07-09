import { describe, expect, it } from "vitest";
import {
  FIRST_CYCLE_TEST_MATRIX,
  LANGUAGE_MAP,
  normalizeLanguage,
  PROVIDER_COMBINATIONS,
  SUPPORTED_LANGUAGE_KEYS
} from "@indic-voice-eval/shared";

describe("first-cycle language scope", () => {
  it("contains only Hindi, Kannada, Telugu, and Tamil", () => {
    expect(SUPPORTED_LANGUAGE_KEYS).toEqual(["hindi", "kannada", "telugu", "tamil"]);
    expect(Object.keys(LANGUAGE_MAP)).toEqual(["hindi", "kannada", "telugu", "tamil"]);
  });

  it("normalizes display names, BCP-47 codes, and IndicTrans2 codes", () => {
    expect(normalizeLanguage("Hindi")).toMatchObject({
      key: "hindi",
      bcp47: "hi-IN",
      indicTrans2: "hin_Deva",
      script: "Devanagari"
    });
    expect(normalizeLanguage("kn-IN").key).toBe("kannada");
    expect(normalizeLanguage("tel_Telu").key).toBe("telugu");
    expect(normalizeLanguage("tam_Taml").key).toBe("tamil");
  });

  it("rejects languages outside the first cycle", () => {
    expect(() => normalizeLanguage("marathi")).toThrow(/Unsupported language/);
    expect(() => normalizeLanguage("malayalam")).toThrow(/Unsupported language/);
  });

  it("defines English-to-regional first-cycle matrix only", () => {
    expect(FIRST_CYCLE_TEST_MATRIX.map((pair) => pair.label)).toEqual([
      "English to Hindi",
      "English to Kannada",
      "English to Telugu",
      "English to Tamil"
    ]);
  });

  it("defines the six required translation and TTS provider combinations", () => {
    expect(PROVIDER_COMBINATIONS.map((combination) => combination.label)).toEqual([
      "Sarvam translation + Sarvam TTS",
      "Bhashini translation + Bhashini TTS",
      "AI4Bharat IndicTrans2 translation + AI4Bharat TTS",
      "AI4Bharat translation + Sarvam TTS",
      "Sarvam translation + AI4Bharat TTS",
      "Bhashini translation + Sarvam TTS"
    ]);
  });
});
