import "dotenv/config";
import cors from "cors";
import express, { type ErrorRequestHandler } from "express";
import morgan from "morgan";
import { evaluationsRouter } from "./routes/evaluations";
import { languagesRouter } from "./routes/languages";
import { providersRouter } from "./routes/providers";
import { testCasesRouter } from "./routes/testCases";

const app = express();
const port = Number(process.env.PORT ?? 8787);

app.use(cors());
app.use(express.json({ limit: "2mb" }));
app.use(morgan("dev"));

app.get("/health", (_request, response) => {
  response.json({
    ok: true,
    service: "indic-voice-eval-api",
    firstCycleLanguages: ["hindi", "kannada", "telugu", "tamil"]
  });
});

app.use("/api/languages", languagesRouter);
app.use("/api/providers", providersRouter);
app.use("/api/evaluations", evaluationsRouter);
app.use("/api/test-cases", testCasesRouter);

const errorHandler: ErrorRequestHandler = (error, _request, response, _next) => {
  response.status(400).json({
    error: error instanceof Error ? error.message : "Unknown API error"
  });
};

app.use(errorHandler);

app.listen(port, () => {
  console.log(`Indic Voice Eval API listening on http://localhost:${port}`);
});
