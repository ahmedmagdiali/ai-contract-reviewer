# Frontend

Next.js 16 (App Router) + TypeScript + Tailwind CSS 4 + shadcn/ui.

```bash
npm install
cp .env.example .env.local   # BACKEND_INTERNAL_URL points `next dev` at the FastAPI server
npm run dev                   # http://localhost:3000
npm run lint && npx tsc --noEmit && npm run build
```

Structure and conventions are described in [../docs/ARCHITECTURE.md](../docs/ARCHITECTURE.md#frontend).
User-facing strings live in `src/lib/i18n/dictionaries/{en,ar}.ts`.
