import { Router } from "express";
import { PROVIDER_COMBINATIONS } from "@indic-voice-eval/shared";
import {
  llmProviders,
  sttProviderStatuses,
  translationProviders,
  ttsProviders
} from "../providers/registry";

export const providersRouter = Router();

providersRouter.get("/", (_request, response) => {
  response.json({
    providerCombinations: PROVIDER_COMBINATIONS,
    sttProviders: sttProviderStatuses,
    llmProviders: Object.values(llmProviders).map((provider) => ({
      id: provider.id,
      displayName: provider.displayName,
      mocked: provider.id === "mock"
    })),
    translationProviders: Object.values(translationProviders).map((provider) => ({
      id: provider.id,
      displayName: provider.displayName,
      mocked: true
    })),
    ttsProviders: Object.values(ttsProviders).map((provider) => ({
      id: provider.id,
      displayName: provider.displayName,
      mocked: true
    }))
  });
});
