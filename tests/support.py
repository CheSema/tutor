from vocab_tutor.decks.drafts import DeckDraft
from vocab_tutor.profile import Profile


async def run_inline(callback, /, *args, **kwargs):
    # Keep test dispatch deterministic in shells that restrict worker threads.
    return callback(*args, **kwargs)


def open_profile(test, language, path=":memory:", *, user_id=1):
    profile = Profile(path, user_id)
    test.addCleanup(profile.close)
    profile.choose_language(language)
    return profile


def save_words(profile, name, *cards):
    DeckDraft(profile).save(profile.study_language, {"name": name, "cards": list(cards)})
    return "AI decks", name


def photo_draft(language):
    if language == "en":
        word = {"prompt": "походный фонарь", "answer": "camping lantern"}
        verb = {
            "prompt": "писать", "answer": "write", "present": "writes", "past": "wrote",
            "participle": "written", "ing": "writing",
            "examples": [{"form": "past", "sentence": "I ___ her a message yesterday."}],
        }
    else:
        word = {"prompt": "the island", "answer": "het eiland"}
        verb = {
            "prompt": "to get up", "answer": "opstaan", "present_ik": "sta op", "present_jij": "staat op",
            "present_hij": "staat op", "past": "stond op", "past_plural": "stonden op",
            "auxiliary": "zijn", "participle": "opgestaan",
            "examples": [{"form": "perfect", "sentence": "Ik ___ om zeven uur."}],
        }
    return {"name": "Photo lesson", "cards": [word], "photo_verbs": [verb], "uncertain": [3]}


def save_photo(profile):
    draft = photo_draft(profile.study_language)
    DeckDraft(profile).save(profile.study_language, draft)
    return "AI decks", draft["name"]
