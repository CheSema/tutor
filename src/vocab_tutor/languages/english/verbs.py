"""English starter verbs for the Russian → English exercise."""

from dataclasses import dataclass
from html import escape

from vocab_tutor.core.answers import normalized
from vocab_tutor.languages.tables import verb_table
from vocab_tutor.locales.messages import say

FORM_LABELS = {
    "infinitive": "Base form",
    "present": "Present simple (he/she)",
    "past": "Past simple",
    "participle": "Past participle",
    "ing": "-ing form",
}
FORM_CUES = {"past": " · I ___ yesterday", "participle": " · I have ___", "ing": " · I am ___"}
FORM_NUMBERS = {"infinitive": "V1", "past": "V2", "participle": "V3"}
FORM_EXAMPLES = {
    "infinitive": "I want to {answer}.",
    "present": "She {answer} every day.",
    "past": "I {answer} yesterday.",
    "participle": "I have {answer}.",
    "ing": "I am {answer}.",
}


def form_name(form):
    label = say("en", FORM_LABELS[form]).lower()
    return f"{FORM_NUMBERS[form]} ({label})" if form in FORM_NUMBERS else label


def display_prompt(prompt):
    """Translate the labels in stored English verb questions, including older decks."""
    for form, label in FORM_LABELS.items():
        cue = FORM_CUES.get(form, "")
        suffix = f" · {label}{cue}"
        if prompt.endswith(suffix):
            return f"{prompt[:-len(suffix)]} · {say('en', label)}{say('en', cue)}"
    return prompt


@dataclass(frozen=True)
class EnglishVerb:
    lemma: str
    russian: str
    present: str
    past: str
    participle: str
    ing: str

    def card(self, *, html: bool = False) -> str:
        title = f"{self.lemma} — {self.russian}"
        if self.lemma == "be":
            past = "was / were"
            people = (("I", "am", "was"), ("you/we/they", "are", "were"), ("he/she/it", "is", "was"))
        else:
            past = self.past
            people = (("I/you/we/they", self.lemma, self.past), ("he/she/it", self.present, self.past))
        principal_forms = verb_table(
            (("V1", "V2", "V3"), (self.lemma, past, self.participle)),
            (12, 12, 12),
            html=html,
        )
        tense_table = verb_table((("", "Простое настоящее", "Простое прошедшее"), *people), (13, 12, 12), html=html)
        forms = (
            ("Форма", "Написание"),
            (say("en", "Base form"), self.lemma),
            (say("en", "Past participle"), self.participle),
            (say("en", "-ing form"), self.ing),
        )
        forms_table = verb_table(forms, (19, 17), html=html)
        example = f"Пример с причастием · I have {self.participle}."
        return "\n\n".join((
            f"<b>{escape(title)}</b>" if html else title,
            principal_forms,
            tense_table,
            forms_table,
            escape(example) if html else example,
        ))

    def explain_error(self, form: str, supplied: str, expected: str) -> str:
        entered = " ".join(supplied.split())
        display = f"{entered[:119]}…" if len(entered) > 120 else entered
        answer = normalized(supplied)
        other_forms = []
        for name in FORM_LABELS:
            if name == form:
                continue
            candidate = answer.removeprefix("to ") if name == "infinitive" else answer
            if candidate == normalized(self.exercise(name)[1]):
                other_forms.append(FORM_NUMBERS.get(name) or form_name(name))
        if self.lemma == "be" and form == "past" and answer == "were":
            other_forms.append("с you/we/they")
        if other_forms:
            display += f" ({' / '.join(other_forms)})"
        lines = [f"Твой ответ: {display}", f"Нужная форма: {form_name(form)}"]
        if form != "participle" or expected != self.participle:
            sample = expected
            if form == "infinitive":
                sample = sample.removeprefix("to ")
            if self.lemma == "be":
                sample += " careful" if form == "ing" else " here"
            lines.append(f"Пример · {FORM_EXAMPLES[form].format(answer=sample)}")
        return "\n".join(lines)

    def exercise(self, form):
        if form == "infinitive":
            return self.russian, self.lemma
        return f"{self.russian} · {FORM_LABELS[form]}{FORM_CUES.get(form, '')}", getattr(self, form)


VERBS = {
    verb.lemma: verb for verb in (
        EnglishVerb("be", "быть", "is", "was", "been", "being"),
        EnglishVerb("have", "иметь", "has", "had", "had", "having"),
        EnglishVerb("do", "делать (выполнять)", "does", "did", "done", "doing"),
        EnglishVerb("go", "идти", "goes", "went", "gone", "going"),
        EnglishVerb("come", "приходить", "comes", "came", "come", "coming"),
        EnglishVerb("make", "делать (создавать)", "makes", "made", "made", "making"),
        EnglishVerb("take", "брать", "takes", "took", "taken", "taking"),
        EnglishVerb("see", "видеть", "sees", "saw", "seen", "seeing"),
        EnglishVerb("eat", "есть (принимать пищу)", "eats", "ate", "eaten", "eating"),
        EnglishVerb("drink", "пить", "drinks", "drank", "drunk", "drinking"),
        EnglishVerb("read", "читать", "reads", "read", "read", "reading"),
        EnglishVerb("work", "работать", "works", "worked", "worked", "working"),
    )
}
