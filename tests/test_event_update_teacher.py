import unittest
from unittest.mock import patch

from moc_event_update_teacher import complete, missing, role_witness, segments


class RaceReaderUpdateTests(unittest.TestCase):
    def setUp(self):
        self.model = dict(
            q={"who finished first": [1, "event"]},
            pred={"placed high": 1, "placed next": 2},
            scopes={"in selection": "qualifying", "in the championship": "final"},
            joins=[],
            topic="race",
        )
        self.prompt = "In selection, Nora placed high and Dax placed next. Which racer won the qualifier?"

    def test_locates_only_missing_source_form(self):
        source = segments(self.prompt)
        self.assertEqual(source["names"], ["Nora", "Dax"])
        self.assertEqual(source["scopes"], "in selection")
        self.assertEqual(
            missing(source, self.model), [("q", "which racer won the qualifier")]
        )

    def test_unrelated_source_cannot_nominate_itself(self):
        source = segments("Who did it? Anna bought paper and Bruno read it.")
        self.assertEqual(missing(source, self.model), [])
        self.assertIsNone(segments("Who did it? Anna bought paper."))

    def test_physical_finish_can_differ_from_official_result(self):
        # A known positive and its name swap are insufficient to admit a raw crossing-order question.
        with patch(
            "moc_event_update_teacher.probe", side_effect=["Nora", "Dax", "Vera"]
        ) as teacher:
            self.assertFalse(role_witness(None, "q", "who crossed first", [1, "event"]))
            self.assertIn("penalty", teacher.call_args.args[3]["story"])

    def test_preliminary_is_not_decisive(self):
        with patch("moc_event_update_teacher.probe", side_effect=["Mara", "Mara"]):
            self.assertFalse(
                role_witness(None, "scopes", "during selection", "qualifying")
            )

    def test_agreement_with_foreground_required(self):
        with (
            patch(
                "moc_event_update_teacher.interpretation",
                return_value=[1, "qualifying"],
            ),
            patch("moc_event_update_teacher.role_witness", return_value=True),
            patch("moc_event_update_teacher.alternatives", return_value=[]),
            patch("moc_event_update_teacher.probe", return_value="Dax"),
        ):
            with self.assertRaisesRegex(ValueError, "Foreground answer disagrees"):
                complete(
                    None,
                    dict(prompt=self.prompt, teacher_answer="Dax"),
                    self.model,
                    segments(self.prompt),
                )

    def test_worker_retry_recovers_only_original_lesson(self):
        import json
        from hashlib import sha256
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from moc_connected_teacher import teacher_configuration
        from moc_event_scope import key, select_key, pack, SELECTOR
        from moc_event_update_teacher import qualify, folder_for, recover
        from moc_ram import RamAdmissions
        from moc_router_cycle import _save
        from test_event_scope import MODEL

        prompt = "Who took the win? Vera finished first and Otis came second."
        native_id = "test-race-request"
        item = dict(
            prompt=prompt,
            teacher_finish="eos",
            teacher_id=native_id,
            teacher_answer="Vera won.",
            id=sha256(("request" + chr(0) + native_id).encode()).hexdigest(),
        )
        teacher = teacher_configuration()
        with TemporaryDirectory() as temp:
            store = RamAdmissions(Path(temp))
            store.admit(key(), pack(MODEL), {"source": "fixture"})
            store.admit(select_key(), list(SELECTOR), {"source": "fixture"})
            folder = folder_for(store, item)

            def acquire(folder, item, model, source):
                _save(
                    folder / ("foreground-" + "a" * 20 + ".json"),
                    dict(
                        native=dict(
                            id="native-graded",
                            teacher_identity=teacher,
                            answer='{"result":"Vera"}',
                        ),
                        user=json.dumps(
                            dict(question=source["q"], reply=item["teacher_answer"])
                        ),
                    ),
                )
                return dict(q={source["q"]: [1, "event"]}), []

            with patch("moc_event_update_teacher.complete", side_effect=acquire):
                original = qualify(item, store, "event_scope")
                self.assertEqual(original["decision"], "admitted")
            with (
                patch(
                    "moc_role_teacher.request_teacher",
                    side_effect=AssertionError("offline"),
                ),
                patch(
                    "moc_event_update_teacher.complete",
                    side_effect=AssertionError("no re-teaching"),
                ),
            ):
                store = RamAdmissions(Path(temp))
                self.assertEqual(qualify(item, store, None), original)
                for change in (
                    dict(teacher_id="another teacher request"),
                    dict(id="another job"),
                    dict(teacher_answer="different"),
                    dict(prompt=prompt.replace("Vera", "Kim")),
                ):
                    self.assertIsNone(qualify({**item, **change}, store, None))
                # Loss of the supporting native receipt or registered edge cannot recover the result.
                receipt = next(folder.glob("foreground-*.json"))
                original_data = receipt.read_bytes()
                receipt.unlink()
                self.assertIsNone(qualify(item, store, None))
                receipt.write_bytes(original_data)
                link = next((Path(temp) / "context-links").glob("*.acl"))
                link.unlink()
                self.assertIsNone(
                    recover(item, store, folder, teacher, segments(prompt))
                )
