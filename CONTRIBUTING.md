# Contributing

Thanks for helping. This project handles confidential documents, so correctness and privacy
come before features.

## Getting set up

Follow the *Quick start* in the [README](README.md). Run the full checks before opening a
pull request:

```bash
cd backend && pytest
cd frontend && npm run lint && npx tsc --noEmit && npm run build
```

## Guidelines

- **Architecture.** Keep the layering described in
  [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): routes → services → repositories. No
  business logic in route handlers. Services own the transaction (`commit()`).
- **Access control.** Every query that touches user data must be scoped by owner in the
  repository. Add a test proving that another user gets `404`.
- **Privacy.** Never log document content, extracted text, AI prompts/outputs, sign-in codes or
  tokens. Log identifiers only.
- **Errors.** Raise `AppError` subclasses with a stable `code`. The frontend translates codes,
  not messages.
- **Migrations.** Schema changes need an Alembic migration
  (`alembic revision --autogenerate -m "…"`). Review the generated file, and make sure
  `alembic check` reports no differences and downgrade works.
- **i18n.** Every user-facing string goes in both `frontend/src/lib/i18n/dictionaries/en.ts`
  and `ar.ts` (TypeScript enforces matching keys). Use logical CSS properties (`ms-`, `pe-`,
  `text-start`) so layouts work in RTL.
- **No fake functionality.** Don't add buttons or pages for features that don't work yet.
- **Dependencies.** Prefer the standard library and existing dependencies. Explain any new
  dependency in the PR.
- **AI output.** (Phase 2+) Must be schema-validated, cite its source page, distinguish
  extracted facts from interpretation, and use `null` when information is not found.

## Pull requests

- Keep PRs focused; describe *why* as well as *what*.
- Include tests for new behaviour and bug fixes.
- Update the docs when behaviour, configuration or the API changes.

## Reporting security issues

See [docs/SECURITY.md](docs/SECURITY.md#reporting-a-vulnerability). Please do not open public
issues for vulnerabilities.
