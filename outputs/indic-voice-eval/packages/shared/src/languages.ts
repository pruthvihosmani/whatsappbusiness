export type LanguageKey = "hindi" | "kannada" | "telugu" | "tamil";

export interface LanguageConfig {
  displayName: string;
  bcp47: string;
  indicTrans2: string;
  script: string;
}

export type InternalLanguage = LanguageConfig & {
  key: LanguageKey;
};

export const LANGUAGE_MAP: Record<LanguageKey, LanguageConfig> = Object.freeze({
  hindi: {
    displayName: "Hindi",
    bcp47: "hi-IN",
    indicTrans2: "hin_Deva",
    script: "Devanagari"
  },
  kannada: {
    displayName: "Kannada",
    bcp47: "kn-IN",
    indicTrans2: "kan_Knda",
    script: "Kannada"
  },
  telugu: {
    displayName: "Telugu",
    bcp47: "te-IN",
    indicTrans2: "tel_Telu",
    script: "Telugu"
  },
  tamil: {
    displayName: "Tamil",
    bcp47: "ta-IN",
    indicTrans2: "tam_Taml",
    script: "Tamil"
  }
});

export const SUPPORTED_LANGUAGE_KEYS = Object.freeze(
  Object.keys(LANGUAGE_MAP) as LanguageKey[]
);

export const LANGUAGE_ALIASES: Record<string, LanguageKey> = Object.freeze({
  hindi: "hindi",
  "hi-in": "hindi",
  "hin_deva": "hindi",
  devanagari: "hindi",
  kannada: "kannada",
  "kn-in": "kannada",
  "kan_knda": "kannada",
  telugu: "telugu",
  "te-in": "telugu",
  "tel_telu": "telugu",
  tamil: "tamil",
  "ta-in": "tamil",
  "tam_taml": "tamil"
});

export function toInternalLanguage(key: LanguageKey): InternalLanguage {
  return {
    key,
    ...LANGUAGE_MAP[key]
  };
}

export function isSupportedLanguageKey(value: string): value is LanguageKey {
  return Object.prototype.hasOwnProperty.call(LANGUAGE_MAP, value);
}

export function normalizeLanguage(value: string): InternalLanguage {
  const normalized = value.trim().toLowerCase().replace(/\s+/g, "-");
  const key = LANGUAGE_ALIASES[normalized];

  if (!key) {
    throw new Error(
      `Unsupported language "${value}". First-cycle scope is Hindi, Kannada, Telugu, and Tamil only.`
    );
  }

  return toInternalLanguage(key);
}

export interface LanguagePair {
  id: string;
  label: string;
  sourceLanguage: "english" | LanguageKey;
  targetLanguage: LanguageKey;
  enabledInFirstCycle: boolean;
}

export const FIRST_CYCLE_TEST_MATRIX: readonly LanguagePair[] = Object.freeze([
  {
    id: "english-to-hindi",
    label: "English to Hindi",
    sourceLanguage: "english",
    targetLanguage: "hindi",
    enabledInFirstCycle: true
  },
  {
    id: "english-to-kannada",
    label: "English to Kannada",
    sourceLanguage: "english",
    targetLanguage: "kannada",
    enabledInFirstCycle: true
  },
  {
    id: "english-to-telugu",
    label: "English to Telugu",
    sourceLanguage: "english",
    targetLanguage: "telugu",
    enabledInFirstCycle: true
  },
  {
    id: "english-to-tamil",
    label: "English to Tamil",
    sourceLanguage: "english",
    targetLanguage: "tamil",
    enabledInFirstCycle: true
  }
]);

export const FUTURE_TEST_MATRIX: readonly LanguagePair[] = Object.freeze([
  {
    id: "hindi-to-hindi",
    label: "Hindi input to Hindi output",
    sourceLanguage: "hindi",
    targetLanguage: "hindi",
    enabledInFirstCycle: false
  },
  {
    id: "kannada-to-kannada",
    label: "Kannada input to Kannada output",
    sourceLanguage: "kannada",
    targetLanguage: "kannada",
    enabledInFirstCycle: false
  },
  {
    id: "telugu-to-telugu",
    label: "Telugu input to Telugu output",
    sourceLanguage: "telugu",
    targetLanguage: "telugu",
    enabledInFirstCycle: false
  },
  {
    id: "tamil-to-tamil",
    label: "Tamil input to Tamil output",
    sourceLanguage: "tamil",
    targetLanguage: "tamil",
    enabledInFirstCycle: false
  },
  {
    id: "hindi-to-kannada",
    label: "Hindi to Kannada",
    sourceLanguage: "hindi",
    targetLanguage: "kannada",
    enabledInFirstCycle: false
  },
  {
    id: "kannada-to-hindi",
    label: "Kannada to Hindi",
    sourceLanguage: "kannada",
    targetLanguage: "hindi",
    enabledInFirstCycle: false
  },
  {
    id: "telugu-to-hindi",
    label: "Telugu to Hindi",
    sourceLanguage: "telugu",
    targetLanguage: "hindi",
    enabledInFirstCycle: false
  },
  {
    id: "tamil-to-hindi",
    label: "Tamil to Hindi",
    sourceLanguage: "tamil",
    targetLanguage: "hindi",
    enabledInFirstCycle: false
  }
]);

export const LANGUAGE_RISKS: Record<LanguageKey, string[]> = Object.freeze({
  hindi: [
    "Formal vs conversational tone",
    "English code-mixing",
    "Numbers, currency, and dates",
    "Government and healthcare vocabulary"
  ],
  kannada: [
    "Proper noun pronunciation",
    "Local place names",
    "Formal written Kannada vs spoken Kannada",
    "English technical terms inside Kannada sentences"
  ],
  telugu: [
    "Natural spoken style",
    "Pronunciation of names and districts",
    "English code-mixed words",
    "Long sentence readability"
  ],
  tamil: [
    "Formal Tamil vs user-friendly spoken Tamil",
    "Pronunciation quality",
    "English technical terms",
    "Proper noun preservation"
  ]
});
