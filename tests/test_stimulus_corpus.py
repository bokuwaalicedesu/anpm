import unittest

from moc_stimulus_corpus import MAX_BYTES, from_document, identity, instruction, split_for


class Stimuli(unittest.TestCase):
    def test_preserves_task_without_promoting_source_roles_or_including_answers(self):
        data = [
            {"role": "system", "content": "Summarize."},
            {"role": "user", "content": "A text."},
            {"role": "assistant", "content": "A donor answer."},
            {"role": "user", "content": "Continue."},
        ]
        (body, prompt), error = instruction(data)
        self.assertIsNone(error)
        self.assertEqual("A text.", body)
        self.assertIn("Summarize.", prompt)
        self.assertNotIn("donor", prompt)
        self.assertNotIn("Continue", prompt)
        self.assertEqual((None, "no_independent_first_user_turn"), instruction(data[2:]))

    def test_exact_input_group_normalization(self):
        self.assertEqual(identity(" Ｆｉｖｅ   Units "), identity("five units"))
        self.assertEqual(split_for(identity("group")), split_for(identity("GROUP")))
        self.assertNotEqual(identity("5 units"), identity("6 units"))

    def test_whole_question_budget(self):
        self.assertEqual(
            instruction([{"role": "user", "content": "界" * (MAX_BYTES // 3 + 1)}])[1],
            "instruction_exceeds_budget",
        )
        self.assertEqual(from_document("a" * 2100)[1], "no_complete_passage")

    def test_document_is_a_bounded_complete_passage(self):
        text = "The components are assembled in a particular order. " * 100
        (group, prompt), err = from_document(text)
        self.assertIsNone(err)
        self.assertTrue(group.endswith("."))
        self.assertIn(group, prompt)
        self.assertLessEqual(len(prompt.encode()), MAX_BYTES)
        self.assertEqual(from_document(text), from_document(text))
