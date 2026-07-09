import { readFile } from "node:fs/promises";
import { Router } from "express";

const TEST_CASES_URL = new URL("../../../../data/test-cases/first-cycle.json", import.meta.url);

export const testCasesRouter = Router();

testCasesRouter.get("/", async (_request, response, next) => {
  try {
    const raw = await readFile(TEST_CASES_URL, "utf8");
    response.type("json").send(raw);
  } catch (error) {
    next(error);
  }
});
