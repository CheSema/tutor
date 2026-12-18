# How Tutor works

The Python package is `vocab_tutor`. Start with [Profile](../src/vocab_tutor/profile.py) to follow a learner from SQLite to the review queue. Each learner has a separate file. Terminal and Telegram both use the same menu and profile.

```mermaid
flowchart TD
    CLI[Terminal] --> Menu
    TG[Telegram] --> Menu
    TG --> Admin[Guest registry and notices]
    TG --> Dialog[Deck editing]
    Dialog --> AI[Optional generation]
    Dialog --> Decks
    Menu --> Profile
    Profile --> Decks
    Profile --> Review
    Review --> Languages[Grading and conjugation]
    Review --> Storage[SQLite and FSRS]
    Decks --> Storage
    AI --> Providers[Codex or chat API]
```

| Package | Where to make a change |
| --- | --- |
| core | Review rounds, corrections, answer targets and spaced recall |
| languages | Dutch and English grammar, starter words and conjugation tables |
| locales | Interface strings, command aliases and deck labels |
| decks | Catalog, drafts, editor, import and validation |
| storage | Schema versions, card queries, session persistence and FSRS |
| interfaces | Terminal, Telegram, menu and deck dialogs |
| admin | Guest access, reports and durable notifications |
| ai | Generation, prompts, quotas, examples and provider clients |

## A review from input to commit

1. The menu routes a typed response to `Review.review_answer`. The current card includes any collection-specific wording.
2. `AnswerTarget` delegates spelling and grammar checks to the course. A missing Dutch article saves a pending question without touching FSRS.
3. The first graded attempt updates the schedule. The history event and the new session state commit together. Correction practice leaves the schedule intact.
4. The interface renders the result. HTML buttons and Telegram polling belong in the adapter.

## Adding a course

1. Pick a stable course code and a prompt language. Keep word and verb identifiers separate. Existing verb rows use a suffix such as `nl-verbs`.
2. Add grading, starter vocabulary and verb forms under `languages/<course>/`. Wire the course into `core/answers.py`, `languages/verbs.py` and `decks/catalog.py`. Check wording in `core/review.py`.
3. Add language selection, labels and command aliases in `locales/messages.py`. Audit two-course conditionals in admin reports, card queries and the example worker.
4. If generation is supported, define validation fields in `decks/formats.py` and course instructions in `ai/prompts.py`. Test with simulated replies.
5. Exercise language switching, corrections, saved drafts, mixed decks, progress isolation and reopening a paused round.

## Changing SQLite

Each file has one role, `profile`, `registry` or `usage`. Its `tutor_schema` row records the role and version. Unversioned Tutor files enter at version zero. Preserve existing `pilot_*` table names, `pilot:` events, stored JSON fields and stable word IDs.

Keep the version-one baseline in `storage/schema.py`. Append a migration function to the matching tuple in `storage/migrations.py`. It runs inside a transaction with the version update. Avoid commits and executescript inside migration functions. Test upgrading an existing file, a second open, rollback after an error and rejection of a newer schema.
