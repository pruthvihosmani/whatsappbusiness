import type { LanguageKey, TranslationProviderId } from "@indic-voice-eval/shared";
import type {
  TranslationProvider,
  TranslationRequest,
  TranslationResponse
} from "../types";
import { estimateCharacterCost, syntheticLatencyMs } from "../mockTiming";

const REGIONAL_TEMPLATES: Record<LanguageKey, (text: string, provider: string) => string> = {
  hindi: (text, provider) =>
    `मॉक आउटपुट: ${provider} का लाइव अनुवाद अभी कॉन्फ़िगर नहीं है। वास्तविक मूल्यांकन के लिए API key जोड़ें। अंग्रेज़ी स्रोत सुरक्षित रखा गया है: ${text}`,
  kannada: (text, provider) =>
    `ಮಾಕ್ ಔಟ್‌ಪುಟ್: ${provider} ಲೈವ್ ಅನುವಾದವನ್ನು ಇನ್ನೂ ಸಂರಚಿಸಲಾಗಿಲ್ಲ. ನಿಜವಾದ ಮೌಲ್ಯಮಾಪನಕ್ಕಾಗಿ API key ಸೇರಿಸಿ. ಇಂಗ್ಲಿಷ್ ಮೂಲವನ್ನು ಉಳಿಸಲಾಗಿದೆ: ${text}`,
  telugu: (text, provider) =>
    `మాక్ అవుట్‌పుట్: ${provider} లైవ్ అనువాదం ఇంకా కాన్ఫిగర్ కాలేదు. నిజమైన మూల్యాంకనం కోసం API key జోడించండి. ఇంగ్లీష్ మూలం ఉంచబడింది: ${text}`,
  tamil: (text, provider) =>
    `மாக் வெளியீடு: ${provider} நேரடி மொழிபெயர்ப்பு இன்னும் அமைக்கப்படவில்லை. உண்மையான மதிப்பீட்டிற்கு API key சேர்க்கவும். ஆங்கில மூல உரை பாதுகாக்கப்பட்டுள்ளது: ${text}`
};

export class PlaceholderTranslationProvider implements TranslationProvider {
  constructor(
    public id: TranslationProviderId,
    public displayName: string,
    private readonly providerWeight: number,
    private readonly unitCostPerThousandCharacters: number
  ) {}

  async translate(request: TranslationRequest): Promise<TranslationResponse> {
    const template = REGIONAL_TEMPLATES[request.targetLanguage.key];
    const text = template(request.text, this.displayName);

    return {
      provider: this.id,
      text,
      latencyMs: syntheticLatencyMs(this.providerWeight, request.text.length, 180),
      estimatedCostUsd: estimateCharacterCost(
        this.unitCostPerThousandCharacters,
        request.text.length
      ),
      mocked: true
    };
  }
}
