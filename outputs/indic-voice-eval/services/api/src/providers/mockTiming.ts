export function syntheticLatencyMs(
  providerWeight: number,
  textLength: number,
  minimumMs: number
): number {
  return Math.round(minimumMs + providerWeight * 35 + textLength * 1.7);
}

export function estimateCharacterCost(
  unitCostPerThousandCharacters: number,
  textLength: number
): number {
  return Number(
    ((Math.max(textLength, 1) / 1000) * unitCostPerThousandCharacters).toFixed(6)
  );
}
