# Provider Comparison Notes

## First-Cycle Rule

For each of Hindi, Kannada, Telugu, and Tamil, test:

1. Sarvam translation + Sarvam TTS
2. Bhashini translation + Bhashini TTS
3. AI4Bharat IndicTrans2 translation + AI4Bharat TTS
4. AI4Bharat translation + Sarvam TTS
5. Sarvam translation + AI4Bharat TTS
6. Bhashini translation + Sarvam TTS

## Provider Independence

The app should not assume a single best provider for all four languages. Translation and TTS should be scored separately because a provider can be strong for one layer or one language and weak for another.

## Current Adapter State

Adapters are placeholders:

- Sarvam translation and TTS
- Bhashini translation and TTS
- AI4Bharat IndicTrans2 translation
- AI4Bharat Indic-TTS

The UI and API already support switching and comparing these combinations. Live clients can replace placeholder adapter classes without changing the UI workflow.
