# Dashboard

React + TypeScript + Vite + Tailwind v4. Talks to the backend through the Vite proxy
(`/api`, `/ws` → `localhost:8000`).

```bash
npm install
npm run dev     # http://localhost:5173 (start the backend first: python -m dronesec serve)
npm run build   # type-check + production build
```

Types in `src/lib/types.ts` mirror `backend/dronesec/models.py`.
Next: video panel with detection overlays (Phase 1b), before/after plan view (Phase 5).
