import { mkdir, readFile, writeFile } from "node:fs/promises";
import path from "node:path";
import type { EvaluationRun, QualityScores } from "@indic-voice-eval/shared";

const DATA_FILE = process.env.EVALUATION_DATA_FILE
  ? path.resolve(process.env.EVALUATION_DATA_FILE)
  : path.resolve(process.cwd(), "data/evaluation-runs.json");

async function ensureDataDir(): Promise<void> {
  await mkdir(path.dirname(DATA_FILE), { recursive: true });
}

export async function readRuns(): Promise<EvaluationRun[]> {
  try {
    const raw = await readFile(DATA_FILE, "utf8");
    return JSON.parse(raw) as EvaluationRun[];
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === "ENOENT") {
      return [];
    }
    throw error;
  }
}

export async function writeRuns(runs: EvaluationRun[]): Promise<void> {
  await ensureDataDir();
  await writeFile(DATA_FILE, `${JSON.stringify(runs, null, 2)}\n`, "utf8");
}

export async function appendRun(run: EvaluationRun): Promise<EvaluationRun> {
  const runs = await readRuns();
  runs.unshift(run);
  await writeRuns(runs);
  return run;
}

export async function updateRunScores(
  id: string,
  scores: Partial<QualityScores>,
  notes?: string
): Promise<EvaluationRun> {
  const runs = await readRuns();
  const index = runs.findIndex((run) => run.id === id);

  if (index === -1 || !runs[index]) {
    throw new Error(`Evaluation run "${id}" was not found.`);
  }

  const updated: EvaluationRun = {
    ...runs[index],
    notes: notes ?? runs[index].notes,
    metrics: {
      ...runs[index].metrics,
      ...scores
    }
  };

  runs[index] = updated;
  await writeRuns(runs);
  return updated;
}

function csvCell(value: unknown): string {
  if (value === null || value === undefined) {
    return "";
  }
  const asString = String(value);
  if (/[",\n]/.test(asString)) {
    return `"${asString.replaceAll('"', '""')}"`;
  }
  return asString;
}

export function runsToCsv(runs: EvaluationRun[]): string {
  const headers = [
    "id",
    "createdAt",
    "prompt",
    "inputMode",
    "inputLanguage",
    "outputLanguage",
    "sttProvider",
    "llmProvider",
    "translationProvider",
    "ttsProvider",
    "regionalText",
    "latencyMs",
    "estimatedCostUsd",
    "failureRate",
    "translationAccuracy",
    "voiceNaturalness",
    "pronunciationQuality",
    "properNounHandling",
    "numberHandling",
    "currencyHandling",
    "dateHandling",
    "codeMixedEnglishHandling",
    "humanQualityScore",
    "status",
    "errorMessage",
    "notes"
  ];

  const rows = runs.map((run) => [
    run.id,
    run.createdAt,
    run.prompt,
    run.inputMode,
    run.inputLanguage,
    run.outputLanguage,
    run.sttProvider,
    run.llmProvider,
    run.providerCombination.translationProvider,
    run.providerCombination.ttsProvider,
    run.regionalText,
    run.metrics.latencyMs,
    run.metrics.estimatedCostUsd,
    run.metrics.failureRate,
    run.metrics.translationAccuracy,
    run.metrics.voiceNaturalness,
    run.metrics.pronunciationQuality,
    run.metrics.properNounHandling,
    run.metrics.numberHandling,
    run.metrics.currencyHandling,
    run.metrics.dateHandling,
    run.metrics.codeMixedEnglishHandling,
    run.metrics.humanQualityScore,
    run.status,
    run.errorMessage,
    run.notes
  ]);

  return [headers, ...rows]
    .map((row) => row.map((cell) => csvCell(cell)).join(","))
    .join("\n");
}
