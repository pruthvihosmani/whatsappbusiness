import type { LLMProvider, LLMRequest, LLMResponse } from "../types";
import { estimateCharacterCost, syntheticLatencyMs } from "../mockTiming";

export class MockLLMProvider implements LLMProvider {
  id = "mock" as const;
  displayName = "Mock controlled English LLM";

  async generate(request: LLMRequest): Promise<LLMResponse> {
    const text = [
      "Controlled evaluation answer:",
      request.prompt.trim(),
      "Keep proper nouns, numbers, currencies, dates, and code-mixed English visible for review."
    ].join(" ");

    return {
      provider: this.id,
      text,
      latencyMs: syntheticLatencyMs(1, text.length, 120),
      estimatedCostUsd: estimateCharacterCost(0.001, text.length),
      mocked: true
    };
  }
}
