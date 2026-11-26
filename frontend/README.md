# Frontend

Next.js (App Router) + TypeScript + Tailwind + shadcn/ui.

    npm ci
    npm run dev        # http://localhost:3000
    npm run lint && npm run typecheck && npm test && npm run build

The backend is called through `src/lib/api.ts` (typed client) and `src/lib/use-run-events.ts` (live events); the contract is `docs/api.md`. The API address is `NEXT_PUBLIC_API_URL`, default `http://localhost:8000`.
