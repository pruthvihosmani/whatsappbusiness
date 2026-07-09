# Evaluation Plan

## First-Cycle Matrix

Each prompt runs across:

1. English to Hindi
2. English to Kannada
3. English to Telugu
4. English to Tamil

The default matrix button runs one provider combination across all four languages. The full matrix button runs all six provider combinations across all four languages, producing 24 runs.

## Later Matrix

Later cycles can enable:

1. Hindi input to Hindi output
2. Kannada input to Kannada output
3. Telugu input to Telugu output
4. Tamil input to Tamil output
5. Hindi to Kannada
6. Kannada to Hindi
7. Telugu to Hindi
8. Tamil to Hindi

These are present in shared config as future tests but are not enabled as the first-cycle default path.

## Captured Metrics

- Translation accuracy
- Voice naturalness
- Pronunciation quality
- Proper noun handling
- Number handling
- Currency handling
- Date handling
- Code-mixed English handling
- Latency
- Estimated cost
- Failure rate
- Human quality score

## Scoring

Use a 1 to 5 score:

- 1 = unusable
- 2 = meaning damaged
- 3 = understandable but awkward
- 4 = good with minor issues
- 5 = production-ready

## Decision Output

For each language, classify:

- Best quality provider
- Best low-cost provider
- Best TTS provider
- Best translation provider
- Recommended production stack

The final report must stay language-wise and must not declare one global winner.
