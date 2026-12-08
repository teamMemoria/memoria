# Frontend tests

Run them from `frontend/` with `npm test`.

Tests sit in two places:

- **Unit tests** sit next to the file they test, named `<file>.test.ts(x)`. For
  example, `features/progress/presenter.test.ts` tests
  `features/progress/presenter.ts`. Use these for presenters, the HTTP adapter
  and single components.
- **App tests** sit in `src/app/` and are named after the screen they cover, for
  example `ProcedureScreen.test.tsx`. They render the whole app through the
  router with in-memory APIs, so they check routing, permissions and screens
  working together.

Shared helpers live in `src/test/`, and nothing in the built app imports from it:

- `TestSetup.tsx` renders the app with in-memory APIs and has helpers such as
  `openCall` and `press`.
- `AssessmentTestSupport.ts` opens an assessment screen for app tests.
- `callReview.test-data.ts`, `progressFixture.ts` and the `dev*.ts` files are the
  sample data and in-memory API implementations.

API interfaces (`ConversationsApi`, `TeamReviewApi` and the others) are defined
once in `src/types/`. The in-memory APIs in `src/test/` and the HTTP adapter in
`src/lib/httpApi.ts` both implement them.
