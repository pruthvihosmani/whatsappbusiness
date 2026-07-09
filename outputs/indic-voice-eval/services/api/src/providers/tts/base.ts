import type { TTSProviderId } from "@indic-voice-eval/shared";
import type {
  TTSProvider,
  TTSRequest,
  TTSResponse
} from "../types";
import { estimateCharacterCost, syntheticLatencyMs } from "../mockTiming";

export class PlaceholderTTSProvider implements TTSProvider {
  constructor(
    public id: TTSProviderId,
    public displayName: string,
    private readonly providerWeight: number,
    private readonly unitCostPerThousandCharacters: number
  ) {}

  async synthesize(request: TTSRequest): Promise<TTSResponse> {
    return {
      provider: this.id,
      bcp47: request.language.bcp47,
      text: request.text,
      playbackMode: "browser-speech-synthesis",
      url: null,
      latencyMs: syntheticLatencyMs(this.providerWeight, request.text.length, 240),
      estimatedCostUsd: estimateCharacterCost(
        this.unitCostPerThousandCharacters,
        request.text.length
      ),
      mocked: true
    };
  }
}
