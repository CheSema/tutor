"""Review queue, saved sessions, answer feedback and FSRS progress."""

from __future__ import annotations

import json
from collections import deque
from copy import deepcopy

from vocab_tutor.core.answers import LIMIT, SKILL, AnswerTarget
from vocab_tutor.core.practice import build_round, practice_target, statistics
from vocab_tutor.core.recall import ONE_DAY, confirmed_word_ids, recall_history
from vocab_tutor.core.session import Session
from vocab_tutor.core.text import normalized
from vocab_tutor.decks.catalog import DeckCatalog
from vocab_tutor.languages.dutch.grading import ARTICLE_PROMPT, ARTICLES
from vocab_tutor.languages.english.verbs import EnglishVerb, display_prompt
from vocab_tutor.languages.verbs import VerbFeedback, find_verb, form_labels, verb_language
from vocab_tutor.locales.messages import button, say
from vocab_tutor.storage.cards import review_card
from vocab_tutor.storage.learning import remember_collection
from vocab_tutor.storage.reviews import ReviewStore

RECALL_INDICATORS = "○◔◑◕●"


class Review:
    def __init__(self, decks: DeckCatalog):
        self.decks = decks
        self.conn = decks.conn
        self.user_id = decks.user_id
        self.store = decks.store
        self.history = ReviewStore(self.conn, self.user_id)
        self.session = self.history.load_session()

    def _save_session(self, session: Session | None) -> None:
        self.history.save_session(session)

    def _set_session(self, session: Session | None) -> None:
        with self.conn:
            self._save_session(session)
        self.session = session

    def verb_progress(self) -> str:
        language = self.decks.study_language
        stored_language = verb_language(language)
        rows = self.history.verbs(stored_language)
        if not rows:
            return ""
        confirmed = confirmed_word_ids(self.conn, self.user_id, stored_language)
        due = {row["word_id"] for row in self._available(verbs_only=True) if row["reps"] > 0}
        lines = [say(language, "Verbs · confirmed on spaced reviews")]
        for form, label in form_labels(language).items():
            cards = {row["word_id"] for row in rows if row["form"] == form}
            if cards:
                lines.append(say(language, "{label}: {confirmed}/{total} · {due} due", label=say(language, label),
                                 confirmed=len(cards & confirmed), total=len(cards), due=len(cards & due)))
        return "\n".join(lines)

    def _available(self, collection: tuple[str, str] | None = None, *,
                   verbs_only: bool = False, due_only: bool = True, limit: int = -1):
        return self.history.available(
            self.decks.study_language, collection, verbs_only=verbs_only, due_only=due_only, limit=limit,
        )

    def start(self, collection: tuple[str, str] | None = None, *, verbs: bool = False) -> str:
        if self.session is not None:
            resumed = deepcopy(self.session)
            resumed.paused = False
            self._set_session(resumed)
            return self.question()
        if collection is None:
            self.decks.seed_verbs(self.decks.study_language)
        rows = self._available(collection, verbs_only=verbs, limit=LIMIT)
        queue = [row["word_id"] for row in rows]
        if not queue:
            template = "No verb forms due. Come back later." if verbs else "No cards due. Come back later."
            return say(self.decks.study_language, template)
        numeric = bool(collection and collection[0] == "Numbers")
        self._set_session(Session(deque(queue), verbs=verbs, numeric=numeric, collection=collection))
        return self.question()

    def start_extra(self, mode):
        if self.session is not None:
            return say(self.decks.study_language, "Finish the open round first.")
        session = build_round(self, mode)
        if not session:
            return say(self.decks.study_language, "No recent mistakes to practise here yet.")
        self._set_session(session)
        return say(self.decks.study_language, "Extra practice · your schedule stays the same.") + "\n\n" + self.question()

    def question(self) -> str:
        session = self.session
        if session is None or session.paused:
            template = "Choose Resume to continue." if session else "Choose Review or a chapter."
            return say(self.decks.study_language, template)
        if session.correction is not None:
            return self._correction_prompt(session.correction)
        if session.article_word is not None:
            return ARTICLE_PROMPT
        if session.mode:
            prompt = session.tasks[str(session.queue[0])]["prompt"]
            return f"{session.shown+1}/{len(session.tasks)} · {prompt}"
        card = review_card(self.conn, session.queue[0], session.collection, numeric=session.numeric)
        prompt = card["prompt"]
        if card["language"] == "en-verbs":
            prompt = display_prompt(prompt)
        return f"{session.shown + 1}/{LIMIT} · {prompt}"

    def pause(self) -> str:
        if self.session is None:
            return self.question()
        paused = deepcopy(self.session)
        paused.paused = True
        self._set_session(paused)
        return say(self.decks.study_language, "Paused. Choose Resume to continue.")

    def stop(self) -> str:
        session = self.session
        self._set_session(None)
        if session is not None and session.shown:
            return self._round_summary(session)
        return say(self.decks.study_language, "Session ended. Reviewed answers were saved.")

    def answer(self, text: str | None) -> str:
        reply = self.review_answer(text)
        return reply.plain_text() if isinstance(reply, VerbFeedback) else reply

    def _correction_prompt(self, target: AnswerTarget) -> str:
        return say(self.decks.study_language, "Type this answer to continue: {answer}", answer=target.text)

    def _practice_correction(self, session: Session, target: AnswerTarget, text: str | None) -> str:
        if text is None or not normalized(text) or not target.matches(text):
            return self._correction_prompt(target)
        next_session = deepcopy(session)
        next_session.correction = None
        self._set_session(next_session if next_session.queue else None)
        continuation = self.question() if next_session.queue else self._round_summary(next_session)
        return f"{say(self.decks.study_language, '✓ Practice complete.')}\n\n{continuation}"

    def review_answer(self, text: str | None) -> str | VerbFeedback:
        session = self.session
        if session is None or session.paused:
            return self.question()
        if text is not None and text.strip().casefold() == "dnk":
            text = None
        if session.correction is not None:
            return self._practice_correction(session, session.correction, text)
        language = self.decks.study_language
        answer = normalized(text) if text is not None else None
        if answer == "":
            return say(language, "Type the answer or choose Don't know.") + "\n" + self.question()
        if session.article_word is not None and answer in ARTICLES:
            text = f"{answer} {session.article_word}"
            answer = text
        word_id = session.queue[0]
        card = review_card(self.conn, word_id, session.collection, numeric=session.numeric)
        card_language = card["language"]
        is_verb = card_language == verb_language(language)
        target_answer, form = card["answer"], card["form"]
        variants = tuple(json.loads(card["variants"])) if card["variants"] else ()
        target = AnswerTarget(target_answer, card_language, form, variants)
        if session.mode:
            target = practice_target(session.tasks[str(word_id)])
            target_answer, form = target.text, target.form
        outcome, feedback = target.evaluate(text)
        if outcome == "missing_article":
            pending = deepcopy(session)
            pending.article_word = answer
            self._set_session(pending)
            return self.question()
        if feedback is None:
            feedback = (say(language, "✓ Correct.") if outcome == "correct"
                        else say(language, "Answer: {answer}.", answer=target_answer))
        grade = "good" if outcome == "correct" else "again"
        event = f"pilot:{outcome}"
        scored = word_id not in session.seen
        session = deepcopy(session)
        session.article_word = None
        session.queue.popleft()
        session.shown += 1
        session.seen.add(word_id)
        if scored:
            session.counts[outcome] += 1

        entry = None
        if is_verb and grade == "again":
            lemma = card["key"].partition(":")[0]
            entry = find_verb(self.conn, self.user_id, language, lemma)
            if entry is not None:
                if session.queue:
                    revealed_ids = self.history.related_forms(card_language, lemma)
                    session.queue = deque(card_id for card_id in session.queue if card_id not in revealed_ids)

        if grade == "again" and normalized(target.text):
            session.correction = target
        next_session = session if session.queue or session.correction is not None else None
        with self.conn:
            if session.mode:
                self.store.log_practice(word_id, grade, f"extra:{session.mode}:{outcome}", text, commit=False)
            elif scored:
                remember_collection(self.conn, word_id, session.collection)
                floor = ONE_DAY if grade == "good" else None
                self.store.record_review(
                    word_id, grade, event, text, direction=SKILL, commit=False,
                    minimum_interval=floor,
                )
            else:
                self.store.log_practice(word_id, grade, event, text, commit=False)
            recall = recall_history(self.conn, self.user_id, card_language, word_id).get(word_id)
            self._save_session(next_session)
        self.session = next_session
        successful_reviews = recall.successful_reviews if recall else 0
        level = min(successful_reviews, len(RECALL_INDICATORS) - 1)
        feedback = f"{feedback}  {RECALL_INDICATORS[level]}"
        continuation = self.question() if next_session else self._round_summary(session)
        if form == "perfect" and outcome == "incorrect":
            auxiliary = "zijn" if target_answer.startswith("ben ") else "hebben"
            continuation = f"This sentence uses {auxiliary}.\n\n{continuation}"
        if entry is not None:
            if isinstance(entry, EnglishVerb) and outcome == "incorrect":
                feedback += "\n" + entry.explain_error(form, text, target_answer)
            return VerbFeedback(feedback, entry, continuation, more_tenses_id=word_id if language == "nl" else None)
        if not is_verb and card["example"]:
            feedback += "\n" + say(language, "Example · {example}", example=card["example"])
        return f"{feedback}\n\n{continuation}"

    def _round_summary(self, session: Session) -> str:
        language = self.decks.study_language
        articles = session.counts["missing_article"] + session.counts["wrong_article"]
        mistakes = say(language, "Errors: {count}", count=session.counts["incorrect"] + articles)
        if articles:
            mistakes += " · " + say(language, "Article errors: {count}", count=articles)

        if session.mode:
            return say(language, "Extra practice · {correct}/{total} correct on the first try. Schedule unchanged.",
                       correct=session.counts["correct"], total=session.shown)

        cards = self._available(session.collection, verbs_only=session.verbs, due_only=False)
        languages = {card["language"] for card in cards}
        confirmed = set()
        for stored_language in languages:
            confirmed.update(confirmed_word_ids(self.conn, self.user_id, stored_language))
        remaining = sum(card["word_id"] not in confirmed for card in cards)
        if languages == {verb_language(language)} or session.verbs:
            remaining_label = "Verb forms still to learn: {remaining} of {total}"
        elif languages == {language}:
            remaining_label = "Words still to learn: {remaining} of {total}"
        else:
            remaining_label = "Cards still to learn: {remaining} of {total}"
        mode = "Chapters & lessons" if session.collection else "Verbs" if session.verbs else "Review"
        return "\n".join((
            say(language, "Session complete · {count} attempts", count=session.shown),
            say(language, "First-try correct: {correct} · {mistakes} · Didn't know: {revealed}",
                correct=session.counts["correct"], mistakes=mistakes, revealed=session.counts["revealed"]),
            say(language, remaining_label, remaining=remaining, total=len(cards)),
            say(language, "Choose {mode} for another round.", mode=button(language, mode)),
        ))

    def progress(self) -> str:
        language = self.decks.study_language
        available = [row for row in self._available() if row["language"] == language]
        due = sum(row["reps"] > 0 for row in available)
        counts = self.history.counts(language)
        if language == "en":
            mistakes = say(language, "Errors: {count}", count=counts.get("pilot:incorrect", 0))
        else:
            article_errors = counts.get("pilot:missing_article", 0) + counts.get("pilot:wrong_article", 0)
            mistakes = say(language, "Article errors: {count}", count=article_errors)
        words = "\n".join((
            say(language, "Due for review: {due} · New words: {new}", due=due, new=len(available) - due),
            say(language, "Confirmed words: {count}", count=len(confirmed_word_ids(self.conn, self.user_id, language))),
            say(language, "Scheduled attempts: {count} · {mistakes}", count=sum(counts.values()), mistakes=mistakes),
        ))
        verbs = self.verb_progress()
        summary = f"{words}\n\n{verbs}" if verbs else words
        return statistics(self) + "\n\n" + summary
