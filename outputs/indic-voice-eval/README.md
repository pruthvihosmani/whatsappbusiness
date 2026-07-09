# Indic Voice Evaluation Test App

Prototype for evaluating Indic-language text and voice provider stacks. The first evaluation cycle is intentionally restricted to four languages: Hindi, Kannada, Telugu, and Tamil.

## What Was Built

- Responsive web test console.
- Node/Express API.
- Shared language map used by both frontend and backend.
- First-cycle language selector with only Hindi, Kannada, Telugu, and Tamil.
- Backend normalization for display names, BCP-47 codes, and IndicTrans2 codes.
- Six required translation and TTS provider combinations.
- English-to-regional first-cycle test matrix.
- Evaluation run logging to local JSON.
- Human quality scoring fields.
- CSV export for test results.
- Language-wise decision summary.
- Seed test cases for numbers, currency, dates, proper nouns, local place names, healthcare, government, and code-mixed English.

## Language Scope

| Language | BCP-47 | IndicTrans2 | Script |
| --- | --- | --- | --- |
| Hindi | `hi-IN` | `hin_Deva` | Devanagari |
| Kannada | `kn-IN` | `kan_Knda` | Kannada |
| Telugu | `te-IN` | `tel_Telu` | Telugu |
| Tamil | `ta-IN` | `tam_Taml` | Tamil |

No other languages are enabled in the first version.

## Provider Combinations

1. Sarvam translation + Sarvam TTS
2. Bhashini translation + Bhashini TTS
3. AI4Bharat IndicTrans2 translation + AI4Bharat TTS
4. AI4Bharat translation + Sarvam TTS
5. Sarvam translation + AI4Bharat TTS
6. Bhashini translation + Sarvam TTS

The app reports recommendations per language. It does not produce a single global provider winner.

## Run Locally

```bash
npm install
npm run dev
```

Open:

- Web app: `http://localhost:5173`
- API health: `http://localhost:8787/health`

## Useful Commands

```bash
npm run check
npm run test
npm run build
```

## API Endpoints

- `GET /api/languages`
- `POST /api/languages/normalize`
- `GET /api/languages/test-matrix`
- `GET /api/providers`
- `GET /api/test-cases`
- `POST /api/evaluations/run`
- `POST /api/evaluations/matrix`
- `PATCH /api/evaluations/:id/scores`
- `GET /api/evaluations/decision-summary`
- `GET /api/evaluations/export.csv`

## What Is Mocked

- LLM generation is mocked as controlled English output.
- Sarvam translation and TTS use live APIs when `SARVAM_API_KEY` is set.
- Bhashini and AI4Bharat adapters are still placeholders.
- TTS adapters return browser speech-synthesis playback instructions using the exact same regional text shown in the UI.
- STT is not active in the first cycle; English text input is prioritized.

## Why Do I See English In The Output?

Because live translation is not connected yet. The current adapters are mocks that label the target language and preserve the English source so the UI, logging, scoring, cost, latency, CSV export, and matrix workflow can be tested before provider credentials are wired in.

For Sarvam, add `SARVAM_API_KEY` to `.env` and restart `npm run dev`. The `sarvam` provider option will then call live translation and live TTS instead of the placeholder adapter.

## What Remains

- Replace placeholder provider adapters with live Sarvam, Bhashini, and AI4Bharat clients.
- Add real audio file storage when provider TTS returns audio bytes.
- Add voice input and STT once English voice is required.
- Add authentication only if internal testing requires it.
- Add a shared database if multiple evaluators need concurrent access.

## Known Risks

- Browser speech synthesis voice availability varies by device and OS.
- Placeholder translations are not quality evidence.
- Provider API pricing, model IDs, and payload formats must be verified before live integration.
- Final recommendations require human scoring data per language and provider stack.
