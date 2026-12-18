"""Resolve and write a card's wording in a collection."""

import json

ACTIVE_VERB = """
    (EXISTS (SELECT 1 FROM pilot_sources p WHERE p.word_id = w.id)
     OR NOT EXISTS (
         SELECT 1 FROM pilot_verb_entries v
         WHERE v.user_id = w.user_id AND v.language || '-verbs' = w.language
           AND v.lemma = substr(w.term, 1, instr(w.term, ':') - 1)
     ))
"""


def review_card(conn, word_id, collection, *, numeric=False):
    if collection is not None:
        card = conn.execute(
            """SELECT language, key, form, prompt, answer, variants, example FROM pilot_deck_cards
               WHERE id = ? AND source = ? AND unit = ? LIMIT 1""",
            (word_id, *collection),
        ).fetchone()
    else:
        card = conn.execute(
            """SELECT c.language, c.key, c.form, c.prompt, c.answer, c.variants, c.example
               FROM pilot_deck_cards c WHERE c.id = ? AND c.has_override
                 AND NOT EXISTS (
                     SELECT 1 FROM pilot_sources p WHERE p.word_id = c.id
                       AND (p.source, p.unit) != (c.source, c.unit)
                 )
               LIMIT 1""",
            (word_id,),
        ).fetchone()
    if card is not None:
        return card
    return conn.execute(
        """SELECT language, key, form, CASE WHEN ? THEN COALESCE(numeral, prompt) ELSE prompt END AS prompt,
                  answer, NULL AS variants, example
           FROM pilot_card_defaults WHERE id = ?""",
        (numeric, word_id),
    ).fetchone()


def save_card_override(conn, word_id, collection, prompt, answer, variants=(), *, replace=True):
    """Write collection wording, preserving existing edits when importing."""
    membership = (word_id, *collection)
    conn.execute(
        """INSERT INTO pilot_set_card_text (word_id, source, unit, prompt, answer) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(word_id, source, unit) DO UPDATE SET prompt=excluded.prompt, answer=excluded.answer
           WHERE ?""",
        (*membership, prompt, answer, replace),
    )
    if variants:
        conn.execute(
            """INSERT INTO pilot_set_card_variants (word_id, source, unit, variants)
               SELECT word_id, source, unit, ? FROM pilot_set_card_text
               WHERE (word_id, source, unit, prompt, answer) = (?, ?, ?, ?, ?)
               ON CONFLICT(word_id, source, unit) DO UPDATE SET variants=excluded.variants
               WHERE ?""",
            (json.dumps(variants, ensure_ascii=False), *membership, prompt, answer, replace),
        )
    elif replace:
        conn.execute(
            "DELETE FROM pilot_set_card_variants WHERE word_id = ? AND source = ? AND unit = ?",
            membership,
        )
