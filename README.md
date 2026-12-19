# Tutor

[Quick start](#try-it-locally) · [Telegram](#telegram) · [Docker and systemd](docs/deployment.md) · [Architecture](docs/architecture.md) · [Changelog](CHANGELOG.md)

Practice Dutch from English or English from Russian. Type answers, correct mistakes, and return to the same round after a restart. Tutor stores progress in SQLite and schedules reviews with FSRS. A missing Dutch article gets a follow-up question before grading.

## Try it locally

Use Linux with Python 3.12 or 3.13 and system time-zone data. Run these commands from the repository root.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
tutor --db data/local.sqlite3
```

Type **Review** to begin, **Language** to switch courses, or **/quit** to exit. You can also run `python -m vocab_tutor`. The first run creates 30 Dutch words and 48 verb exercises. The English course includes 40 starter words. Local study needs only the Python package `fsrs` and works offline.

A first practice round looks like this.

```text
> Review
1/10 · the water
> water
Right word. What’s the article? Send it on its own or with the word.
> het
```

To start with your own Dutch material, give a new profile a UTF-8 tab-separated file with this header and one row per card.

```tsv
term	prompt	source	unit	locator
de roos	the rose	Garden	Flowers	1
```

```sh
tutor --db data/garden.sqlite3 --deck examples/garden.tsv
DUTCH_DECK_DB=data/garden.sqlite3 DUTCH_DECK_OWNER=1 dutch-deck sets
```

## Study tools

- **Mistakes** (`/mistakes`) revisits up to ten unresolved misses from the past 30 days in the current course. **Focus** (`/focus`) picks up to five exercises, including Dutch articles, verb forms, sentence gaps and spelling cues. Neither round moves the FSRS schedule or counts towards scheduled accuracy.
- **Progress** compares first attempts across two rolling weeks and shows recent difficult cards and the next seven days of reviews. The forecast excludes unseen cards.
- The optional command `/hints` toggles a quiet line in the welcome reply when at least five previously studied cards are due. It appears at most once per 24 hours across courses. There are no scheduled reminder messages.

Under **Decks**, choose **Edit set** then **Rename set** to rename a deck. Use **Export** to get a Tutor JSON file in Telegram or a JSON line in the terminal. It contains the selected material, including your own wording. Check it before sharing. Learner IDs and review history stay local.

Choose **Import** and send that JSON in the same course, a UTF-8 TSV file with columns `prompt` and `answer`, or lines such as `the house | het huis`. File transfers support up to 1,000 cards and 1 MiB. **Merge** takes set numbers such as `1 3`. Both flows preview the result before you name a new set. The first occurrence in list order wins. **Dupes** shows up to ten overlaps by normalized answer or verb form. Existing sets stay in place.

## Telegram

The first question has a one-time keyboard. Use the keyboard icon in the message field to reopen it. Tutor leaves your typing keyboard alone between questions. The fallback command is `/commands`. You can also type `dnk`, `/pause`, `/resume` or `/stop` directly. The main keyboard returns when the round ends.

Install the optional adapter with `python -m pip install '.[telegram]'`. Create a bot with BotFather. Put its token and your numeric Telegram user ID in the environment. For a local shell you can copy `.env.example` to `.env`, restrict it with `chmod 600 .env`, then fill in the values before running the following commands.

```sh
set -a
. ./.env
set +a
tutor --telegram --db data/owner.sqlite3 --guest-dir data/users
```

Use one polling process per token and a separate database for each owner. Send **/start** in a private chat. Omit `--guest-dir` to disable guests. With guests enabled, Tutor sends requests directly to the owner and checks pending notices every 30 seconds. Use the buttons or `/approve ID`, `/ban ID`, `/unban ID`. The owner can use `/users`, `/stats` and `/profile ID`. Admin messages are in Russian.

To queue a weekly report, run `python -m vocab_tutor.admin.notices --db data/owner.sqlite3 --guest-dir data/users` on Mondays after 09:00 Europe/Amsterdam. The running bot delivers it. Scheduling is external.

## Optional AI decks

Set `PILOT_OPENAI_API_KEY` and choose `openai` or `openrouter` in `PILOT_AI_PROVIDER`. Override the model with `PILOT_OPENAI_MODEL`. The **Make deck** flow can send topics, draft content, edits and photos to the provider. Requests may incur charges. The optional Codex CLI adapter requires a separately authenticated installation and the variables `PILOT_CODEX_BIN`, `PILOT_CODEX_HOME` and `PILOT_CODEX_MODEL`. The configured API serves as fallback. Leave the key and CLI settings unset for local grading without AI.

## Data and development

Keep the data directory private. Profiles contain answers and drafts. The guest registry stores Telegram IDs, names, access status and activity. Back up active databases with the SQLite backup API. Test any existing profile on a copy first. No personal decks, textbook chapters or service credentials are distributed.

Install development tools with `python -m pip install -e ".[telegram,dev]"`. Run `./run-tests` and `ruff check src tests`. The tests use temporary databases and simulated services. To test the installed wheel instead, run `python -m unittest discover -s tests -v`.

Tutor is licensed under the [MIT License](LICENSE). The original Vocab Tutor license is included in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). The standalone storage implementation uses the published FSRS package directly. No external repository checkout, private bot, system service or shared socket is required.
