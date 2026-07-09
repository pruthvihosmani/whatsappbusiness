import { useEffect, useMemo, useState, type ReactNode } from "react";
import {
  Download,
  Gauge,
  Keyboard,
  Languages,
  Mic,
  Play,
  RefreshCw,
  Save,
  ServerCog,
  Star
} from "lucide-react";
import type {
  DecisionSummary,
  EvaluationRun,
  LanguageKey,
  ProviderCombination
} from "@indic-voice-eval/shared";
import { api, type LanguagesResponse, type TestCase } from "./api";

type ScoreDraft = Record<string, Partial<EvaluationRun["metrics"]> & { notes?: string }>;

const DEFAULT_PROMPT =
  "Explain how a patient named Ravi can book an appointment on 15 August, pay Rs 500, and receive the report by email.";

function formatCurrency(value: number): string {
  return `$${value.toFixed(5)}`;
}

function displayScore(value: number | null): string {
  return value === null ? "Not scored" : `${value}/5`;
}

function playAudio(run: EvaluationRun): void {
  if (run.audio.playbackMode === "provider-audio" && run.audio.url) {
    window.speechSynthesis.cancel();
    void new Audio(run.audio.url).play();
    return;
  }

  window.speechSynthesis.cancel();
  const utterance = new SpeechSynthesisUtterance(run.audio.text);
  utterance.lang = run.audio.bcp47;
  window.speechSynthesis.speak(utterance);
}

function buildEmptyDecision(languages: LanguageKey[]): DecisionSummary {
  return Object.fromEntries(
    languages.map((language) => [
      language,
      {
        bestQualityProvider: "",
        bestLowCostProvider: "",
        bestTtsProvider: "",
        bestTranslationProvider: "",
        recommendedProductionStack: ""
      }
    ])
  ) as DecisionSummary;
}

export function App() {
  const [languagesResponse, setLanguagesResponse] = useState<LanguagesResponse | null>(null);
  const [providerCombinations, setProviderCombinations] = useState<ProviderCombination[]>([]);
  const [runs, setRuns] = useState<EvaluationRun[]>([]);
  const [decisionSummary, setDecisionSummary] = useState<DecisionSummary | null>(null);
  const [testCases, setTestCases] = useState<TestCase[]>([]);
  const [prompt, setPrompt] = useState(DEFAULT_PROMPT);
  const [selectedLanguage, setSelectedLanguage] = useState<LanguageKey>("hindi");
  const [selectedCombinationId, setSelectedCombinationId] = useState(
    "sarvam-translation__sarvam-tts"
  );
  const [busyLabel, setBusyLabel] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [scoreDraft, setScoreDraft] = useState<ScoreDraft>({});

  const languages = languagesResponse?.supportedLanguageKeys ?? [];
  const languageMap = languagesResponse?.languages;
  const languageRisks = languagesResponse?.risks;
  const selectedCombination = providerCombinations.find(
    (combination) => combination.id === selectedCombinationId
  );

  const dashboard = useMemo(() => {
    const totalRuns = runs.length;
    const completed = runs.filter((run) => run.status === "completed");
    const avgLatency =
      completed.length === 0
        ? 0
        : completed.reduce((sum, run) => sum + run.metrics.latencyMs, 0) / completed.length;
    const avgCost =
      completed.length === 0
        ? 0
        : completed.reduce((sum, run) => sum + run.metrics.estimatedCostUsd, 0) /
          completed.length;
    const failureRate =
      totalRuns === 0
        ? 0
        : runs.filter((run) => run.status === "failed").length / totalRuns;
    const coveredLanguages = new Set(runs.map((run) => run.outputLanguage)).size;

    return {
      totalRuns,
      avgLatency,
      avgCost,
      failureRate,
      coveredLanguages
    };
  }, [runs]);

  async function refreshData(): Promise<void> {
    const [nextRuns, nextSummary] = await Promise.all([
      api.getRuns(),
      api.getDecisionSummary()
    ]);
    setRuns(nextRuns);
    setDecisionSummary(nextSummary);
  }

  useEffect(() => {
    async function load() {
      try {
        const [nextLanguages, nextProviders, nextRuns, nextSummary, nextTestCases] =
          await Promise.all([
            api.getLanguages(),
            api.getProviders(),
            api.getRuns(),
            api.getDecisionSummary(),
            api.getTestCases()
          ]);
        setLanguagesResponse(nextLanguages);
        setProviderCombinations(nextProviders.providerCombinations);
        setRuns(nextRuns);
        setDecisionSummary(nextSummary);
        setTestCases(nextTestCases);
      } catch (loadError) {
        setError(loadError instanceof Error ? loadError.message : "Failed to load app data.");
      }
    }

    void load();
  }, []);

  async function withBusy<T>(label: string, action: () => Promise<T>): Promise<T | null> {
    setBusyLabel(label);
    setError(null);
    try {
      return await action();
    } catch (actionError) {
      setError(actionError instanceof Error ? actionError.message : "Action failed.");
      return null;
    } finally {
      setBusyLabel(null);
    }
  }

  async function handleRunSingle(): Promise<void> {
    const run = await withBusy("Running single evaluation", () =>
      api.runEvaluation({
        prompt,
        outputLanguage: selectedLanguage,
        providerCombinationId: selectedCombinationId
      })
    );
    if (run) {
      await refreshData();
    }
  }

  async function handleRunMatrix(runAllProviderCombinations: boolean): Promise<void> {
    const runsCreated = await withBusy(
      runAllProviderCombinations ? "Running all 24 matrix tests" : "Running four-language matrix",
      () =>
        api.runMatrix({
          prompt,
          providerCombinationId: selectedCombinationId,
          runAllProviderCombinations
        })
    );
    if (runsCreated) {
      await refreshData();
    }
  }

  async function handleSaveScore(run: EvaluationRun): Promise<void> {
    const draft = scoreDraft[run.id] ?? {};
    const updated = await withBusy("Saving score", () => api.updateScores(run.id, draft));
    if (updated) {
      setScoreDraft((current) => {
        const next = { ...current };
        delete next[run.id];
        return next;
      });
      await refreshData();
    }
  }

  function updateDraft(runId: string, field: string, value: string): void {
    setScoreDraft((current) => ({
      ...current,
      [runId]: {
        ...current[runId],
        [field]: value === "" ? null : Number(value)
      }
    }));
  }

  const summary = decisionSummary ?? buildEmptyDecision(languages);

  return (
    <main className="app-shell">
      <header className="topbar">
        <div>
          <p className="eyebrow">First evaluation cycle</p>
          <h1>Indic Voice Evaluation</h1>
          <p className="subtitle">
            Four-language provider testing for regional text and voice output.
          </p>
        </div>
        <div className="status-strip" aria-label="Supported languages">
          {languages.map((language) => (
            <span key={language}>{languageMap?.[language]?.displayName}</span>
          ))}
        </div>
      </header>

      {error ? <div className="error-banner">{error}</div> : null}

      <section className="dashboard-grid" aria-label="Evaluation summary">
        <MetricCard label="Total runs" value={String(dashboard.totalRuns)} icon={<Gauge />} />
        <MetricCard
          label="Average latency"
          value={`${Math.round(dashboard.avgLatency)} ms`}
          icon={<RefreshCw />}
        />
        <MetricCard
          label="Average cost"
          value={formatCurrency(dashboard.avgCost)}
          icon={<ServerCog />}
        />
        <MetricCard
          label="Languages covered"
          value={`${dashboard.coveredLanguages}/4`}
          icon={<Languages />}
        />
      </section>

      <section className="workspace-grid">
        <form className="panel console-panel" onSubmit={(event) => event.preventDefault()}>
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Test console</p>
              <h2>Prompt and provider setup</h2>
            </div>
            <div className="mode-switch" aria-label="Input mode">
              <button className="mode-button active" type="button">
                <Keyboard size={16} />
                Text
              </button>
              <button className="mode-button" type="button" disabled title="Later cycle">
                <Mic size={16} />
                Voice
              </button>
            </div>
          </div>

          <div className="mock-warning">
            Live translation is not connected yet. Current Sarvam, Bhashini, and
            AI4Bharat options are adapter placeholders that preserve the English source.
          </div>

          <label className="field">
            <span>English prompt</span>
            <textarea
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              rows={7}
            />
          </label>

          <div className="field-row">
            <label className="field">
              <span>Output language</span>
              <select
                value={selectedLanguage}
                onChange={(event) => setSelectedLanguage(event.target.value as LanguageKey)}
              >
                {languages.map((language) => (
                  <option key={language} value={language}>
                    {languageMap?.[language]?.displayName}
                  </option>
                ))}
              </select>
            </label>

            <label className="field">
              <span>Provider combination</span>
              <select
                value={selectedCombinationId}
                onChange={(event) => setSelectedCombinationId(event.target.value)}
              >
                {providerCombinations.map((combination) => (
                  <option key={combination.id} value={combination.id}>
                    {combination.label}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <div className="action-row">
            <button className="primary-button" type="button" onClick={() => void handleRunSingle()}>
              <Play size={17} />
              Run selected test
            </button>
            <button
              className="secondary-button"
              type="button"
              onClick={() => void handleRunMatrix(false)}
            >
              <Languages size={17} />
              Run four-language matrix
            </button>
            <button
              className="secondary-button"
              type="button"
              onClick={() => void handleRunMatrix(true)}
            >
              <ServerCog size={17} />
              Run all 24 tests
            </button>
          </div>

          {busyLabel ? <p className="busy-line">{busyLabel}...</p> : null}

          <div className="testcase-list">
            <div className="subheading">Seed prompts</div>
            {testCases.map((testCase) => (
              <button
                key={testCase.id}
                className="testcase-button"
                type="button"
                onClick={() => setPrompt(testCase.prompt)}
              >
                <span>{testCase.title}</span>
                <small>{testCase.category}</small>
              </button>
            ))}
          </div>
        </form>

        <aside className="panel">
          <div className="panel-heading">
            <div>
              <p className="eyebrow">Current scope</p>
              <h2>Language risks</h2>
            </div>
          </div>
          <div className="risk-list">
            {languages.map((language) => (
              <section key={language} className="risk-block">
                <h3>{languageMap?.[language]?.displayName}</h3>
                <p>
                  {languageMap?.[language]?.bcp47} · {languageMap?.[language]?.indicTrans2} ·{" "}
                  {languageMap?.[language]?.script}
                </p>
                <ul>
                  {(languageRisks?.[language] ?? []).map((risk) => (
                    <li key={risk}>{risk}</li>
                  ))}
                </ul>
              </section>
            ))}
          </div>
        </aside>
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">Evaluation results</p>
            <h2>Provider comparison runs</h2>
          </div>
          <a className="link-button" href={api.exportCsvUrl()}>
            <Download size={17} />
            Export CSV
          </a>
        </div>

        {runs.length === 0 ? (
          <div className="empty-state">
            Run a selected test, the four-language matrix, or all 24 provider-language tests.
          </div>
        ) : (
          <div className="result-grid">
            {runs.map((run) => (
              <article key={run.id} className="result-card">
                <div className="result-card-header">
                  <div>
                    <h3>{languageMap?.[run.outputLanguage]?.displayName}</h3>
                    <p>{run.providerCombination.label}</p>
                  </div>
                  <div className="result-actions">
                    {run.audio.mocked ? <span className="mock-badge">Mock adapter</span> : null}
                    <button
                      className="icon-button"
                      type="button"
                      title="Play regional text"
                      onClick={() => playAudio(run)}
                    >
                      <Play size={18} />
                    </button>
                  </div>
                </div>
                <p className="regional-text">{run.regionalText}</p>
                <div className="compact-metrics">
                  <span>{run.metrics.latencyMs} ms</span>
                  <span>{formatCurrency(run.metrics.estimatedCostUsd)}</span>
                  <span>{displayScore(run.metrics.humanQualityScore)}</span>
                </div>
                <div className="score-editor">
                  <label>
                    <span>Human score</span>
                    <select
                      value={
                        scoreDraft[run.id]?.humanQualityScore ??
                        run.metrics.humanQualityScore ??
                        ""
                      }
                      onChange={(event) =>
                        updateDraft(run.id, "humanQualityScore", event.target.value)
                      }
                    >
                      <option value="">Not scored</option>
                      {[1, 2, 3, 4, 5].map((score) => (
                        <option key={score} value={score}>
                          {score}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    <span>Translation</span>
                    <select
                      value={
                        scoreDraft[run.id]?.translationAccuracy ??
                        run.metrics.translationAccuracy ??
                        ""
                      }
                      onChange={(event) =>
                        updateDraft(run.id, "translationAccuracy", event.target.value)
                      }
                    >
                      <option value="">Not scored</option>
                      {[1, 2, 3, 4, 5].map((score) => (
                        <option key={score} value={score}>
                          {score}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    <span>Voice</span>
                    <select
                      value={
                        scoreDraft[run.id]?.voiceNaturalness ??
                        run.metrics.voiceNaturalness ??
                        ""
                      }
                      onChange={(event) =>
                        updateDraft(run.id, "voiceNaturalness", event.target.value)
                      }
                    >
                      <option value="">Not scored</option>
                      {[1, 2, 3, 4, 5].map((score) => (
                        <option key={score} value={score}>
                          {score}
                        </option>
                      ))}
                    </select>
                  </label>
                  <button
                    className="save-button"
                    type="button"
                    title="Save scores"
                    onClick={() => void handleSaveScore(run)}
                  >
                    <Save size={16} />
                    Save
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="panel">
        <div className="panel-heading">
          <div>
            <p className="eyebrow">Decision report</p>
            <h2>Language-wise recommendations</h2>
          </div>
          <Star aria-hidden="true" />
        </div>
        <div className="decision-table-wrap">
          <table className="decision-table">
            <thead>
              <tr>
                <th>Language</th>
                <th>Best quality provider</th>
                <th>Best low-cost provider</th>
                <th>Best TTS provider</th>
                <th>Best translation provider</th>
                <th>Recommended production stack</th>
              </tr>
            </thead>
            <tbody>
              {languages.map((language) => (
                <tr key={language}>
                  <th scope="row">{languageMap?.[language]?.displayName}</th>
                  <td>{summary[language]?.bestQualityProvider}</td>
                  <td>{summary[language]?.bestLowCostProvider}</td>
                  <td>{summary[language]?.bestTtsProvider}</td>
                  <td>{summary[language]?.bestTranslationProvider}</td>
                  <td>{summary[language]?.recommendedProductionStack}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <footer className="footer-note">
        API: {api.baseUrl}. Current provider combination: {selectedCombination?.label ?? "Loading"}.
        Scores use the 1 to 5 evaluation scale.
      </footer>
    </main>
  );
}

function MetricCard({
  label,
  value,
  icon
}: {
  label: string;
  value: string;
  icon: ReactNode;
}) {
  return (
    <article className="metric-card">
      <div className="metric-icon">{icon}</div>
      <div>
        <p>{label}</p>
        <strong>{value}</strong>
      </div>
    </article>
  );
}
