# Changelog

## 0.3.6

- Skip Telegram startup in the external notification worker unless a guest approval is ready. Owner notifications still use the local relay on every run.

## 0.3.5

- Open card search directly from the home keyboard. Keep quiet reminders in the welcome reply and use `/hints` to toggle them.

## 0.3.4

- Restore the Telegram keyboard icon during practice and leave the keyboard unchanged between questions.

## 0.3.3

- Align the Decks keyboard to a 3×3 grid. Choose Edit set and then Rename set to rename a deck.

## 0.3.2

- Group home and deck actions into three compact rows in both courses. Previous button names remain valid.

## 0.3.1

- Hide the Telegram reply keyboard throughout training. Use `/commands` for one-time controls.

## 0.3.0

- Practise recent mistakes and targeted exercises separately from scheduled reviews.
- Compare weekly accuracy, inspect difficult cards and see the review forecast.
- Toggle quiet hints inside the welcome reply.
- Import, export, merge and check decks for duplicates in both courses.

## 0.2.1

- Support optional external notification workers and a private administrator socket.
- Read older starter catalogs and allow a custom shared source.

## 0.2.0

- Grouped the review engine, language rules, storage, deck management, interfaces and AI clients into packages.
- Added versioned SQLite migrations for learner profiles, guest access and AI usage.
- Centralized environment settings and kept earlier command-line entry points.
- Added deployment examples and an architecture guide.

Python imports for internal modules have changed. Use `vocab_tutor.profile.Profile` for direct access. The `tutor` and `dutch-deck` commands, environment names and stored identifiers remain compatible.

## 0.1.0

- First standalone terminal and Telegram distribution for EN → NL and RU → EN.
