"""Tests for the agent loop, with a simulated Gemini."""

import unittest

from google.genai import types

from agent import KEEP_TURNS, MAX_STEPS, Agent
from gemini import AIError
from test_reader import FakeGemini, api_error, reply
from test_store import Base


def text(words):
    return reply(types.Part(text=words))


def call(name, call_id="c1", **args):
    return types.Part(function_call=types.FunctionCall(id=call_id, name=name, args=args),
                      thought_signature=b"keep-me")


class AgentTests(Base):
    def agent(self, *replies):
        self.fake = FakeGemini(*replies)
        return Agent(self.fake, self.store)

    def test_runs_a_tool_then_answers(self):
        self.save()
        result = self.agent(reply(call("total_spent", category="electricity")),
                            text("You spent PKR 4560.50.")).answer("Electricity?")
        self.assertEqual(result["answer"], "You spent PKR 4560.50.")
        self.assertEqual([(s["tool"], s["ok"]) for s in result["steps"]], [("total_spent", True)])
        _, asked, answered = self.fake.calls[1]["contents"]
        self.assertEqual(asked.parts[0].thought_signature, b"keep-me")
        response = answered.parts[0].function_response
        self.assertEqual((response.id, response.name), ("c1", "total_spent"))
        self.assertEqual(response.response["totals"][0]["total"], "4560.50")

    def test_several_tools_in_one_step(self):
        result = self.agent(reply(call("bills_due", "a", days=7), call("search_bills", "b")),
                            text("Nothing.")).answer("?")
        self.assertEqual(len(result["steps"]), 2)
        parts = self.fake.calls[1]["contents"][2].parts
        self.assertEqual([p.function_response.id for p in parts], ["a", "b"])

    def test_model_can_recover_from_a_bad_call(self):
        result = self.agent(reply(call("total_spent", date_from="January")),
                            reply(call("total_spent", date_from="2026-01-01")),
                            text("Nothing yet.")).answer("?")
        self.assertEqual([s["ok"] for s in result["steps"]], [False, True])

    def test_never_loops_forever(self):
        agent = self.agent(*[reply(call("search_bills")) for _ in range(MAX_STEPS + 5)])
        with self.assertRaisesRegex(AIError, "stopped after"):
            agent.answer("?")
        self.assertEqual(len(self.fake.calls), MAX_STEPS)
        self.assertEqual(agent.turns, [])

    def test_failed_question_is_not_remembered(self):
        agent = self.agent(text("Hi."), reply(call("search_bills")), api_error(429), text("Yes."))
        agent.answer("first")
        with self.assertRaises(AIError):
            agent.answer("second")
        agent.answer("third")
        sent = [m.parts[0].text for m in self.fake.calls[-1]["contents"]]
        self.assertEqual(sent, ["first", "Hi.", "third"])

    def test_memory_is_limited(self):
        agent = self.agent(*[text("ok")] * (KEEP_TURNS + 3))
        for i in range(KEEP_TURNS + 3):
            agent.answer(f"q{i}")
        self.assertEqual(len(agent.turns), KEEP_TURNS)
        self.assertEqual(agent.turns[0][0].parts[0].text, "q3")

    def test_model_is_told_the_date(self):
        self.agent(text("ok")).answer("?")
        self.assertIn("Saturday, 2026-12-26", self.fake.calls[0]["config"].system_instruction)


if __name__ == "__main__":
    unittest.main()
