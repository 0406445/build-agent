# E2E (Playwright)

```bash
cd tests/e2e
npm install
npx playwright install chromium
npx playwright test --reporter=line
```

`playwright.config.ts` starts (or reuses) the API (`:7101`) and web (`:7100`).
Requires Docker container `agent-builder-project-postgres` (cleanup uses `docker exec`).
Tests do not assert model replies (no `OLLAMA_API_KEY` needed).
