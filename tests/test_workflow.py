"""Synthetic pipeline and crash-recovery tests. No supplier traffic."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from story_to_song import SongWorkflow
from story_to_song.gateway import ProviderFailure
from story_to_song.storage import session_lock
from story_to_song.engine.generations.providers import mureka
from tests.fixtures import MODEL_LAYERED, UNDERSTANDING_V4


class FakeGateway:
    def __init__(self):
        self.calls = []

    def invoke(self, message, **kwargs):
        self.calls.append(deepcopy(message))
        stage = message.get("stage")
        if stage == "understanding":
            return deepcopy(UNDERSTANDING_V4)
        if stage == "planning_generation":
            return deepcopy(MODEL_LAYERED)
        if stage == "review_craft":
            return {"passed": True, "issues": [], "rhyme_claims": [],
                    "craft_checks": {"lyrics": {"passed": True, "note": "Synthetic test"},
                                     "music_prompt": {"passed": True, "note": "Synthetic test"}}}
        if message["operation"] == "submit_music":
            return {"id": "synthetic-task"}
        if message["operation"] == "query_music":
            return {"status": "succeeded", "choices": [{"url": "https://cdn.mureka.ai/synthetic.mp3"}]}
        raise AssertionError(stage)


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.directory = Path(self.temporary.name) / "session"
        self.gateway = FakeGateway()

    def seed_approved(self):
        workflow = SongWorkflow(self.directory, self.gateway)
        workflow.state = {"phase": "approved", "approved": True, "pending": None, "events": [],
                          "approved_draft": {"music_mode": "lyrics", "lyrics": "Synthetic lyrics",
                                             "music_prompt": "Acoustic pop.", "vocal_gender": "female"}}
        workflow.save()
        return workflow

    def test_resume_music_without_another_paid_submit(self):
        with session_lock(self.directory):
            workflow = self.seed_approved()
            workflow.generate()
            reopened = SongWorkflow(self.directory, self.gateway)
            self.assertEqual(reopened.poll(), "succeeded")
            self.assertEqual(reopened.state["phase"], "complete")
            with self.assertRaises(ValueError):
                reopened.generate()
        self.assertEqual([m["operation"] for m in self.gateway.calls], ["submit_music", "query_music"])

    def test_unknown_submit_is_never_automatically_replayed(self):
        with session_lock(self.directory):
            workflow = self.seed_approved()
            self.gateway.invoke = lambda *a, **k: (_ for _ in ()).throw(ProviderFailure("timeout", True))
            with self.assertRaises(ProviderFailure):
                workflow.generate()
            reopened = SongWorkflow(self.directory, FakeGateway())
            with self.assertRaises(RuntimeError):
                reopened.generate()
            self.assertEqual(reopened.gateway.calls, [])

    def test_saved_response_recovers_before_next_operation(self):
        with session_lock(self.directory):
            workflow = self.seed_approved()
            request = {"provider": "mureka", "operation": "submit_music", "revision": workflow.state["approved_draft"]}
            workflow._call(request)  # Simulate interruption before recording the task ID.
            reopened = SongWorkflow(self.directory, self.gateway)
            reopened.generate()
            self.assertEqual(reopened.state["music_task_id"], "synthetic-task")
            self.assertEqual(len(self.gateway.calls), 1)

    def test_private_permissions_and_concurrent_session_rejection(self):
        with session_lock(self.directory):
            self.seed_approved()
            self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)
            self.assertEqual((self.directory / "session.json").stat().st_mode & 0o777, 0o600)
            with self.assertRaises(RuntimeError):
                with session_lock(self.directory):
                    pass

    def test_approval_is_required(self):
        with session_lock(self.directory):
            workflow = self.seed_approved()
            workflow.state["phase"] = "draft_ready"
            with self.assertRaises(ValueError):
                workflow.generate()
            self.assertEqual(self.gateway.calls, [])

    def test_one_song_and_separate_lyrics_parameters(self):
        with patch.object(mureka, "_request", return_value={"id": "synthetic"}) as request:
            for mode in ("lyrics", "instrumental"):
                mureka.submit_music("synthetic-key", 10, {"music_mode": mode, "lyrics": "Synthetic chorus.",
                                    "music_prompt": "Acoustic pop.", "vocal_gender": None})
                payload = request.call_args.args[-1]
                self.assertEqual(payload["n"], 1)
                self.assertEqual("lyrics" in payload, mode == "lyrics")
                self.assertNotIn("Synthetic chorus", payload["prompt"])

    def test_writing_pipeline_uses_extracted_engine(self):
        with session_lock(self.directory):
            workflow = SongWorkflow(self.directory, self.gateway)
            workflow.start({"love_moment": "那天你陪我在车站等到很晚。", "vocal_type": "female",
                            "lyric_language": "zh", "music_mode": "lyrics"})
            workflow.run()
            self.assertEqual(workflow.state["phase"], "draft_ready")
            workflow.approve()
            workflow.generate()
            workflow.poll()
            self.assertEqual(workflow.state["phase"], "complete")

    def test_missing_key_is_reported_without_secret_output(self):
        from story_to_song.gateway import Gateway
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(ProviderFailure, "^provider_not_configured$"):
                Gateway().invoke({"provider": "siliconflow", "operation": "agent_stage"})

if __name__ == "__main__":
    unittest.main()

class InterviewTests(unittest.TestCase):
    def test_interview_options_free_text_summary_and_confirmation(self):
        from story_to_song.engine.agents.interview.guided import PHASES
        class InterviewGateway:
            def invoke(self, message, **kwargs):
                stage = message["stage"]
                if stage == "interview_guided":
                    answers = message["payload"]["input"]["answers"]
                    if not answers:
                        return {"coverage": dict.fromkeys(PHASES), "question": {
                            "phase": "event", "title": "哪一件事让你想为对方写歌？", "help": "",
                            "options": ["一起等车", "一起做饭", "一起散步", "一起看展", "一起旅行"],
                            "option_kind": "experience",
                        }}
                    text = answers[0]["text"]
                    return {"coverage": {phase: {"answer_id": 1, "quote": text} if phase in
                                         ("emotion", "portrait", "event", "event_detail") else None
                                         for phase in PHASES}, "question": None}
                if stage == "interview_guided_summary":
                    return {"composition": "complete", "reason": "我想记下朋友陪我等车的温暖。", "boundaries": []}
                if stage == "interview_summary_check":
                    return {"acceptable": True, "findings": []}
                raise AssertionError(stage)
        with tempfile.TemporaryDirectory() as directory:
            with session_lock(directory):
                workflow = SongWorkflow(directory, InterviewGateway())
                workflow.start({}, interview=True)
                self.assertEqual(workflow.run(), "interview")
                workflow.answer("她是急性子，却陪我等了两小时，我很感激。", option=0)
                self.assertEqual(workflow.run(), "brief_ready")
                self.assertEqual(workflow.state["answers"][0]["option"], "我想把这份关系里的快乐唱出来。")
                workflow.confirm_brief()
                self.assertEqual(workflow.state["phase"], "writing")
                self.assertEqual(workflow.state["answers"], [])


class ProductionParityTests(unittest.TestCase):
    def test_initial_interview_question_does_not_call_a_model(self):
        with tempfile.TemporaryDirectory() as directory, session_lock(directory):
            gateway = FakeGateway()
            flow = SongWorkflow(directory, gateway)
            flow.start({}, interview=True)
            self.assertEqual(flow.state["question"]["phase"], "emotion")
            self.assertEqual(flow.run(), "interview")
            self.assertEqual(gateway.calls, [])

    def test_streaming_gateway_preserves_preview_and_final_result(self):
        from story_to_song.gateway import Gateway
        import subprocess
        preview = {"preview": {"understanding": "Synthetic preview"}}
        body = json.dumps(preview) + "\n" + json.dumps({"ok": True, "result": {"summary": "Synthetic final"}})
        with patch.dict("os.environ", {"SILICONFLOW_API_KEY": "synthetic-only"}), patch(
            "story_to_song.gateway.subprocess.run", return_value=subprocess.CompletedProcess([], 0, body, "")
        ) as child:
            previews = []
            result = Gateway().invoke({"provider": "siliconflow", "operation": "agent_stage"}, on_preview=previews.append)
            self.assertTrue(json.loads(child.call_args.kwargs["input"])["stream_preview"])
            self.assertEqual(previews, [preview["preview"]])
            self.assertEqual(result, {"summary": "Synthetic final"})

    def test_writer_configuration_and_revision_match_production_defaults(self):
        with tempfile.TemporaryDirectory() as directory, session_lock(directory):
            flow = SongWorkflow(directory, FakeGateway())
            flow.start({"love_moment": "那天你陪我在车站等到很晚。"})
            state = flow.state["writer"]
            self.assertTrue(state["direct_to_planning"])
            self.assertEqual(state["review_model_id"], "deepseek-ai/DeepSeek-V4-Flash")
            self.assertIn("arrangement_variety", state)
            flow.state.update(phase="draft_ready")
            flow.state["writer"]["draft"] = {"understanding": "测试", "lyrics": "朋友陪我等车。",
                "music_prompt": "Acoustic pop.", "music_mode": "lyrics", "vocal_gender": "female"}
            flow.revise("副歌短一点", "lyrics")
            self.assertTrue(flow.state["writer"]["direct_to_planning"])
            self.assertEqual(flow.state["writer"]["input"]["supplements"], [])


class PollRecoveryTests(unittest.TestCase):
    def test_cli_retries_read_only_query_without_resubmitting(self):
        from story_to_song.cli import wait_for_music
        class Flow:
            state = {"phase": "music_pending"}
            queries = 0
            def poll(self):
                self.queries += 1
                if self.queries == 1:
                    raise ProviderFailure("provider_unavailable", uncertain=True)
                self.state["phase"] = "complete"
                return "succeeded"
        flow = Flow()
        with patch("story_to_song.cli.time.sleep"), patch("builtins.print"):
            wait_for_music(flow, 60)
        self.assertEqual(flow.queries, 2)
        self.assertEqual(flow.state["phase"], "complete")
