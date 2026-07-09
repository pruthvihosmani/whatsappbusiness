import { Router } from "express";
import {
  FIRST_CYCLE_TEST_MATRIX,
  FUTURE_TEST_MATRIX,
  LANGUAGE_MAP,
  LANGUAGE_RISKS,
  normalizeLanguage,
  SUPPORTED_LANGUAGE_KEYS
} from "@indic-voice-eval/shared";

export const languagesRouter = Router();

languagesRouter.get("/", (_request, response) => {
  response.json({
    supportedLanguageKeys: SUPPORTED_LANGUAGE_KEYS,
    languages: LANGUAGE_MAP,
    risks: LANGUAGE_RISKS,
    firstCycleOnly: true
  });
});

languagesRouter.post("/normalize", (request, response, next) => {
  try {
    const language = String(request.body?.language ?? "");
    response.json(normalizeLanguage(language));
  } catch (error) {
    next(error);
  }
});

languagesRouter.get("/test-matrix", (_request, response) => {
  response.json({
    firstCycle: FIRST_CYCLE_TEST_MATRIX,
    future: FUTURE_TEST_MATRIX
  });
});
