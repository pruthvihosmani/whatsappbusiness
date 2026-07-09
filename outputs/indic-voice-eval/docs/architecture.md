# Architecture

The app uses a provider-adapter architecture so business logic does not depend directly on Sarvam, Bhashini, or AI4Bharat.

## Structure

```text
apps/web              React evaluation console and dashboard
services/api          Express API, provider registry, evaluation logging
packages/shared       Language map, provider combinations, test matrix, shared types
data/test-cases       First-cycle prompt set
```

## Core Contracts

- `LLMProvider.generate(prompt)`
- `TranslationProvider.translate(text, sourceLanguage, targetLanguage)`
- `TTSProvider.synthesize(text, language)`
- `EvaluationLogger` through local JSON storage
- `CostEstimator` through adapter-level cost estimates

## Text and Voice Consistency

The API creates one final `regionalText` value per run. The audio payload uses that exact same text:

```ts
audio.text === regionalText
```

Provider adapters must preserve this invariant when live services are added.

## First-Cycle Language Enforcement

The single source of truth is `packages/shared/src/languages.ts`.

Both UI selectors and API validation import:

- `LANGUAGE_MAP`
- `SUPPORTED_LANGUAGE_KEYS`
- `normalizeLanguage`
- `FIRST_CYCLE_TEST_MATRIX`

This keeps Hindi, Kannada, Telugu, and Tamil aligned across all layers.
