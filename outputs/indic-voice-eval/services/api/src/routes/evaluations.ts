import { Router } from "express";
import {
  FIRST_CYCLE_TEST_MATRIX,
  PROVIDER_COMBINATIONS,
  QUALITY_SCORE_FIELDS
} from "@indic-voice-eval/shared";
import { buildDecisionSummary } from "../evaluation/decision";
import { runEvaluation } from "../evaluation/runEvaluation";
import { readRuns, runsToCsv, updateRunScores } from "../evaluation/store";

export const evaluationsRouter = Router();

evaluationsRouter.get("/", async (_request, response, next) => {
  try {
    response.json(await readRuns());
  } catch (error) {
    next(error);
  }
});

evaluationsRouter.post("/run", async (request, response, next) => {
  try {
    const run = await runEvaluation({
      prompt: String(request.body?.prompt ?? ""),
      outputLanguage: String(request.body?.outputLanguage ?? ""),
      providerCombinationId: String(request.body?.providerCombinationId ?? ""),
      inputMode: request.body?.inputMode === "voice" ? "voice" : "text",
      llmProvider: "mock"
    });

    response.status(201).json(run);
  } catch (error) {
    next(error);
  }
});

evaluationsRouter.post("/matrix", async (request, response, next) => {
  try {
    const prompt = String(request.body?.prompt ?? "");
    const requestedCombinationId = String(request.body?.providerCombinationId ?? "");
    const runAllProviderCombinations = Boolean(request.body?.runAllProviderCombinations);
    const combinations = runAllProviderCombinations
      ? PROVIDER_COMBINATIONS
      : PROVIDER_COMBINATIONS.filter(
          (combination) => combination.id === requestedCombinationId
        );

    if (combinations.length === 0) {
      throw new Error("A valid providerCombinationId is required for matrix runs.");
    }

    const runs = [];
    for (const combination of combinations) {
      for (const pair of FIRST_CYCLE_TEST_MATRIX) {
        runs.push(
          await runEvaluation({
            prompt,
            outputLanguage: pair.targetLanguage,
            providerCombinationId: combination.id,
            inputMode: "text",
            llmProvider: "mock"
          })
        );
      }
    }

    response.status(201).json(runs);
  } catch (error) {
    next(error);
  }
});

evaluationsRouter.patch("/:id/scores", async (request, response, next) => {
  try {
    const scores: Record<string, number | null> = {};

    for (const field of QUALITY_SCORE_FIELDS) {
      const raw = request.body?.[field];
      if (raw === null || raw === "") {
        scores[field] = null;
      } else if (raw !== undefined) {
        const numeric = Number(raw);
        if (!Number.isFinite(numeric) || numeric < 1 || numeric > 5) {
          throw new Error(`${field} must be a score from 1 to 5.`);
        }
        scores[field] = numeric;
      }
    }

    const updated = await updateRunScores(
      request.params.id,
      scores,
      request.body?.notes === undefined ? undefined : String(request.body.notes)
    );

    response.json(updated);
  } catch (error) {
    next(error);
  }
});

evaluationsRouter.get("/decision-summary", async (_request, response, next) => {
  try {
    response.json(buildDecisionSummary(await readRuns()));
  } catch (error) {
    next(error);
  }
});

evaluationsRouter.get("/export.csv", async (_request, response, next) => {
  try {
    const csv = runsToCsv(await readRuns());
    response.header("Content-Type", "text/csv; charset=utf-8");
    response.attachment("indic-voice-evaluation-runs.csv");
    response.send(csv);
  } catch (error) {
    next(error);
  }
});
