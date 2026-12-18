import json
import sqlite3
from contextlib import closing
from fcntl import LOCK_EX, flock
from io import BytesIO
from pathlib import Path
from subprocess import TimeoutExpired
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from support import photo_draft, run_inline

from vocab_tutor.ai.generator import DeckGenerator
from vocab_tutor.ai.prompts import CHECK_SAVED_ENTRIES, EDIT_DONE, FILTER_SAVED_ENTRIES
from vocab_tutor.ai.providers.chat import ChatClient
from vocab_tutor.ai.providers.codex import CodexClient
from vocab_tutor.ai.quota import Quota
from vocab_tutor.decks.formats import GenerationError, RetryableGenerationError, validate_photo_deck


class DeckGeneratorTests(IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.generator = DeckGenerator(
            ChatClient("sk-or-test-key", "openai/gpt-4.1-mini", "openrouter"), Quota(Path(tmp.name) / "usage.sqlite3"),
        )
        self.enterContext(patch("vocab_tutor.ai.generator.asyncio", SimpleNamespace(to_thread=run_inline)))
        self.requests = []

    def mock_provider(self, status, result):
        response = {"status": status, "result": result}

        def request(url_request, *, timeout):
            self.requests.append(json.loads(url_request.data))
            envelope = {"choices": [{"message": {"content": json.dumps(response)}}]}
            return BytesIO(json.dumps(envelope).encode())

        return patch("vocab_tutor.ai.providers.chat.urlopen", side_effect=request)

    async def test_off_topic_request_returns_fixed_message(self):
        with self.mock_provider("outside_deck", None):
            with self.assertRaisesRegex(GenerationError, "Tutor creates and edits vocabulary decks"):
                await self.generator.generate(1, "en", "Tell a joke")
        self.assertEqual(len(self.requests), 1)
        system_prompt = self.requests[0]["messages"][0]["content"]
        self.assertIn("outside_deck", system_prompt)
        self.assertIn("only job", system_prompt)
        with closing(sqlite3.connect(self.generator.quota.usage_path)) as db:
            self.assertEqual(db.execute("SELECT n FROM generations WHERE user_id = 1").fetchone(), (0,))

    async def test_invalid_scope_response_is_rejected(self):
        with self.mock_provider("outside_deck", {"text": "not a deck"}):
            with self.assertRaises(RetryableGenerationError):
                await self.generator.generate(1, "en", "School")

    async def test_normal_text_generation_returns_validated_cards(self):
        result = {"name": "Camping", "cards": [{
            "answer": "camping lantern", "prompt": "походный фонарь", "example": "I have a camping lantern.",
        }]}
        with self.mock_provider("deck", result):
            draft = await self.generator.generate(1, "en", "1 word about camping")
        self.assertEqual(draft["cards"], result["cards"])
        self.assertTrue(self.requests[0]["response_format"]["json_schema"]["strict"])
        system = self.requests[0]["messages"][0]["content"]
        self.assertIn("Supply a determiner with a singular count noun", system)
        self.assertIn("Rewrite any sentence that fails", system)

    async def test_dutch_deck_requests_grammatical_usage_of_the_exact_infinitive(self):
        card = {"answer": "blijven", "prompt": "to stay", "example": "Wil jij hier blijven?"}
        with self.mock_provider("deck", {"name": "Common verbs", "cards": [card]}):
            draft = await self.generator.generate(1, "nl", "1 common verb")
        self.assertEqual(draft["cards"], [card])
        system = self.requests[0]["messages"][0]["content"]
        self.assertIn("Use the whole answer as written", system)
        self.assertIn("Wil jij hier blijven?", system)
        self.assertIn("correct finite form for the subject", system)
        self.assertIn("Use null if you cannot produce a correct, natural example", system)

    async def test_natural_request_for_twenty_verbs_generates_forms_in_batches(self):
        topic = "Мне нужно 20 самых частых нидерландских глаголов в разных временах"
        base = photo_draft("nl")["photo_verbs"][0]
        verbs = [{**base, "answer": f"test{letter}en", "prompt": f"to perform action {letter}"}
                 for letter in "abcdefghijklmnopqrst"]
        results = iter([
            {"count": 20, "verb_forms": True},
            {"name": "Common verbs", "cards": verbs[:12]},
            {"name": "Common verbs", "cards": verbs[12:]},
        ])

        def request(url_request, *, timeout):
            self.requests.append(json.loads(url_request.data))
            response = {"status": "deck", "result": next(results)}
            return BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(response)}}]}).encode())

        with patch("vocab_tutor.ai.providers.chat.urlopen", side_effect=request):
            draft = await self.generator.generate(1, "nl", topic, interpret_request=True)

        self.assertEqual(draft["requested"], 20)
        self.assertEqual(draft["verb_language"], "nl")
        self.assertEqual(len(draft["cards"]), 20)
        self.assertTrue(all({"present_hij", "past", "participle"} <= card.keys() for card in draft["cards"]))
        self.assertIn("exactly 12", self.requests[1]["messages"][0]["content"])
        self.assertIn("exactly 8", self.requests[2]["messages"][0]["content"])
        exclusions = json.loads(self.requests[2]["messages"][1]["content"])["exclude_answers_from_earlier_batches"]
        self.assertEqual(exclusions, [card["answer"] for card in verbs[:12]])

    async def test_codex_uses_the_deck_schema_and_returns_a_validated_result(self):
        self.generator.client.codex = CodexClient(Path("/mock/tutor-codex"), self.generator.quota.usage_path.parent, "gpt-test")
        result = {"name": "Camping", "cards": [{"answer": "lantern", "prompt": "фонарь", "example": None}]}

        def codex(command, **kwargs):
            schema = Path(command[command.index("--output-schema") + 1])
            self.assertEqual(json.loads(schema.read_text())["required"], ["status", "result"])
            self.assertIn("--ephemeral", command)
            self.assertGreater(kwargs["timeout"], 40)
            self.assertLessEqual(kwargs["timeout"], 60)
            self.assertEqual(set(kwargs["env"]), {"PATH", "LANG", "CODEX_HOME"})
            self.assertIn("1 word about camping", kwargs["input"])
            output = json.dumps({"status": "deck", "result": result})
            return SimpleNamespace(returncode=0, stdout=json.dumps({
                "type": "item.completed", "item": {"type": "agent_message", "text": output},
            }))

        with patch("vocab_tutor.ai.providers.codex.subprocess.run", side_effect=codex), \
             patch("vocab_tutor.ai.providers.chat.urlopen", side_effect=AssertionError("Unexpected fallback")):
            draft = await self.generator.generate(1, "en", "1 word about camping")
        self.assertEqual(draft["cards"], [{"answer": "lantern", "prompt": "фонарь"}])

    async def test_codex_timeout_falls_back_to_openrouter(self):
        self.generator.client.codex = CodexClient(Path("/mock/tutor-codex"), self.generator.quota.usage_path.parent, "gpt-test")
        result = {"name": "Camping", "cards": [{"answer": "lantern", "prompt": "фонарь", "example": None}]}
        with patch("vocab_tutor.ai.providers.codex.subprocess.run", side_effect=TimeoutExpired("codex", 60)), \
             self.mock_provider("deck", result):
            draft = await self.generator.generate(1, "en", "1 word about camping")
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(draft["cards"][0]["answer"], "lantern")

    async def test_busy_shared_codex_login_uses_openrouter_without_starting_a_second_process(self):
        home = self.generator.quota.usage_path.parent
        self.generator.client.codex = CodexClient(Path("/mock/tutor-codex"), home, "gpt-test")
        result = {"name": "Camping", "cards": [{"answer": "lantern", "prompt": "фонарь", "example": None}]}
        with (home / "tutor-request.lock").open("a") as lock:
            flock(lock, LOCK_EX)
            with patch("vocab_tutor.ai.providers.codex.LOCK_WAIT_SECONDS", 0), \
                 patch("vocab_tutor.ai.providers.codex.subprocess.run") as run, self.mock_provider("deck", result):
                draft = await self.generator.generate(1, "en", "1 word about camping")
            run.assert_not_called()
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(draft["cards"][0]["answer"], "lantern")

    def test_batch_examples_keep_only_the_right_word_and_index(self):
        result = {"examples": [
            {"index": 1, "example": "Ik pak de fiets."},
            {"index": 2, "example": "Ik pak de fiets."},
            {"index": 0, "example": "Ik lees het boek."},
            {"index": 3, "example": "Ik eet een vijfde van de taart."},
            {"index": 4, "example": "Wil jij hier blijven?"},
            {"index": 5, "example": None},
        ]}
        with self.mock_provider("deck", result):
            examples = self.generator.generate_word_examples("nl", [
                ("the bike", "de fiets"), ("the book", "het boek"), ("one fifth", "een vijfde*"),
                ("to stay", "blijven"), ("excuse me", "pardon"),
            ])
        self.assertEqual(examples, {
            0: "Ik pak de fiets.", 2: "Ik eet een vijfde van de taart.", 3: "Wil jij hier blijven?",
        })
        system = self.requests[0]["messages"][0]["content"]
        self.assertIn("Wil jij hier blijven?", system)
        self.assertIn("one entry per input index", system)

    async def test_photo_generation_sends_image_and_returns_typed_draft(self):
        for language in ("en", "nl"):
            with self.subTest(language=language):
                result = photo_draft(language)
                with self.mock_provider("deck", result):
                    draft = await self.generator.generate_from_photo(1, language, b"photo", "image/png", "Lesson 7")
                request = self.requests[-1]
                self.assertEqual(draft["photo_verbs"], result["photo_verbs"])
                self.assertEqual(request["messages"][1]["content"][-1], {
                    "type": "image_url", "image_url": {"url": "data:image/png;base64,cGhvdG8="},
                })
                system = request["messages"][0]["content"]
                self.assertIn("source data", system)
                self.assertIn("fill in each blank mentally", system)
                self.assertIn("Omit pronouns from conjugation fields", system)
                self.assertIn("reread each sentence for grammar", system)

    async def test_draft_tool_request_and_continuation_can_add_to_an_empty_filtered_draft(self):
        draft = {"name": "Travel", "cards": [
            {"prompt": "the train", "answer": "de trein"}, {"prompt": "the bike", "answer": "de fiets"},
        ]}
        instruction = "Remove items in other decks and add the tram."
        with self.mock_provider("deck", FILTER_SAVED_ENTRIES):
            call = await self.generator.revise(1, "nl", draft, instruction, allow_saved_filter=True)
        self.assertEqual(call, FILTER_SAVED_ENTRIES)
        initial = json.loads(self.requests[0]["messages"][-2]["content"])
        self.assertEqual(set(initial), {"name", "total", "cards"})
        self.assertEqual(len(initial["cards"]), 2)

        new_card = {"prompt": "the tram", "answer": "de tram"}
        result = {"name": None, "keep_first": None, "remove": [], "replace": [], "add": [new_card]}
        with self.mock_provider("deck", result):
            revised = await self.generator.revise(
                1, "nl", {**draft, "cards": []}, instruction, filtered_count=2,
            )
        snapshot = json.loads(self.requests[1]["messages"][-2]["content"])
        self.assertEqual(snapshot["cards"], [])
        self.assertEqual(snapshot["tool_result"], {**FILTER_SAVED_ENTRIES, "removed": 2})
        self.assertEqual(revised["cards"], [new_card])
        self.assertNotIn("tool_result", revised)
        self.assertIn("reread each sentence for grammar", self.requests[1]["messages"][0]["content"])
        with closing(sqlite3.connect(self.generator.quota.usage_path)) as db:
            self.assertEqual(db.execute("SELECT n FROM generations WHERE user_id = 1").fetchone(), (1,))

    async def test_photo_tool_continuation_sees_the_filtered_photo_draft(self):
        draft = validate_photo_deck(photo_draft("nl"), "nl")
        filtered = {**draft, "photo_verbs": []}
        with self.mock_provider("deck", EDIT_DONE):
            revised = await self.generator.revise(1, "nl", filtered, "Remove saved entries", filtered_count=1)
        snapshot = json.loads(self.requests[0]["messages"][-1]["content"])
        self.assertEqual(snapshot["tool_result"], {**FILTER_SAVED_ENTRIES, "removed": 1})
        self.assertEqual(snapshot["draft"], filtered)
        self.assertEqual(revised, filtered)
        self.assertIn("fill in each blank mentally", self.requests[0]["messages"][0]["content"])

    async def test_check_and_filter_work_at_the_generation_limit_but_adding_cards_does_not(self):
        for _ in range(10):
            self.generator.quota.reserve(1)
        draft = {"name": "Travel", "cards": [{"prompt": "the train", "answer": "de trein"}]}
        with self.mock_provider("deck", CHECK_SAVED_ENTRIES):
            result = await self.generator.revise(1, "nl", draft, "Are there any repeats?", allow_saved_filter=True)
        self.assertEqual(result, CHECK_SAVED_ENTRIES)
        with self.mock_provider("deck", FILTER_SAVED_ENTRIES):
            result = await self.generator.revise(1, "nl", draft, "Only unique cards", allow_saved_filter=True)
        self.assertEqual(result, FILTER_SAVED_ENTRIES)
        empty = {**draft, "cards": []}
        with self.mock_provider("deck", EDIT_DONE):
            self.assertEqual(await self.generator.revise(1, "nl", empty, "Only unique cards", filtered_count=1), empty)

        patch = {"name": None, "keep_first": None, "remove": [], "replace": [],
                 "add": [{"prompt": "the tram", "answer": "de tram"}]}
        with self.mock_provider("deck", patch):
            with self.assertRaisesRegex(GenerationError, "limit for generating"):
                await self.generator.revise(1, "nl", draft, "Add the tram", allow_saved_filter=True)
        with closing(sqlite3.connect(self.generator.quota.usage_path)) as db:
            self.assertEqual(db.execute("SELECT n FROM generations WHERE user_id = 1").fetchone(), (10,))

    async def test_saved_edit_sends_each_card_type_and_accepts_both_additions(self):
        draft = {"saved_collection": ["AI decks", "Test"], "name": "Test", "sets": [], "cards": [
            {"key": "lantern", "language": "en", "answer": "lantern", "prompt": "фонарь"},
            {"key": "write:past", "language": "en-verbs", "answer": "wrote", "prompt": "писать"},
        ]}
        result = {
            "name": None, "keep_first": None, "remove": [], "replace": [], "copy": [],
            "add": [{"answer": "notebook", "prompt": "тетрадь"}],
            "add_verbs": [{"answer": "go", "prompt": "идти", "past": "went", "present": "goes",
                           "participle": "gone", "ing": "going"}],
        }
        with self.mock_provider("deck", result):
            edit = await self.generator.plan_saved_edit(
                1, "en", draft, "Add a word and a verb", allow_saved_filter=True,
            )
        self.assertEqual(edit, result)
        request = self.requests[0]
        snapshot = json.loads(request["messages"][1]["content"])
        self.assertEqual([card["form"] for card in snapshot["cards"]], [None, "past"])
        self.assertNotIn("tool_result", snapshot)
        self.assertIn("reread each sentence for grammar", request["messages"][0]["content"])
        schema = request["response_format"]["json_schema"]["schema"]
        self.assertIn("tool", schema["properties"]["result"]["anyOf"][0]["required"])
        self.assertIn("add_verbs", schema["properties"]["result"]["anyOf"][1]["required"])

    def test_photo_validation_repairs_reversed_columns_and_ignores_non_row_notes(self):
        raw = photo_draft("en")
        raw["cards"] = [{"prompt": "camping lantern", "answer": "походный фонарь"}]
        raw["uncertain"] = [3, "tell a joke"]
        raw["photo_verbs"][0]["examples"] = [{"form": "past", "sentence": "I wrote yesterday."}]
        validated = validate_photo_deck(raw, "en")
        self.assertEqual(validated["cards"], photo_draft("en")["cards"])
        self.assertEqual(validated["uncertain"], [3])
        self.assertEqual(validated["photo_verbs"][0]["examples"][0]["sentence"], "I ___ yesterday.")
