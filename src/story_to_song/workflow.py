"""Resumable interview → reviewed draft → explicit approval → single music task."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import time
import uuid

from .gateway import Gateway, ProviderFailure
from .storage import session_lock, write_private
from .engine.agents.service import prepare_input, execute_stage, AgentProviderError
from .engine.agents.workflow import advance, check_call_budget, stage_after_answers
from .engine.agents.interview.guided import checked_coverage, coordinate_question, can_inherit_coverage
from .engine.agents.interview.summary import summary_reason
from .engine.agents.interview.summary_check import summary_findings

DEFAULTS = {
    "recipient": "someone", "relationship": "friend", "occasion": "daily",
    "recipient_name": "", "interface_language": "zh", "expression_tone": "light",
    "music_mode": "lyrics", "lyric_language": "zh", "vocal_type": "auto",
    "intent": "auto", "mood": "auto", "instruments": "auto", "tempo": "auto",
    "lyric_message": "", "love_moment": "",
}


class SongWorkflow:
    """Use inside session_lock. A directory belongs to one local creator."""

    def __init__(self, directory, gateway=None, *, review_model_id=None, recent_instruments=()):
        self.directory = Path(directory)
        self.path = self.directory / "session.json"
        self.gateway = gateway or Gateway()
        from .engine.agents.providers.siliconflow import MODEL_ID, validate_review_model
        self.review_model_id = validate_review_model(review_model_id or MODEL_ID)
        self.recent_instruments = deepcopy(list(recent_instruments))
        self.state = json.loads(self.path.read_text()) if self.path.exists() else None

    def save(self):
        write_private(self.path, self.state)

    def start(self, direction, *, interview=False):
        if self.state:
            raise ValueError("Session already exists; choose a new directory")
        direction = {**DEFAULTS, **direction}
        # Validate input using the same creator input contract as the extracted engine.
        prepare_input({**direction, "love_moment": direction["love_moment"] or "等待访谈补充"})
        if not interview and not direction["love_moment"].strip():
            raise ValueError("Provide love_moment, or start an interview")
        self.state = {
            "version": 1, "phase": "interview" if interview else "writing", "direction": direction,
            "answers": [], "coverage": {}, "question": None, "summary_repairs": 0,
            "events": [], "pending": None, "approved": False,
        }
        if interview and direction["love_moment"].strip():
            self.state["answers"] = [{"id": 1, "question": "作者提供的故事",
                                      "text": direction["love_moment"], "option": "", "_guided_phase": "seed"}]
        if not interview:
            self.state["writer"] = self._prepare_writer(direction)
            self.state["writer_stage"], self.state["writer_calls"] = "understanding", 0
        elif not self.state["answers"]:
            from .engine.creations.interview_starter import starter_question
            self.state["question"] = starter_question(direction)
        self.save()

    def _prepare_writer(self, direction, instruction="", previous=None, target="all"):
        from .engine.agents.arrangement_variety import arrangement_variety
        binding = self.state.get("writer", {}).get("lyric_message_binding")
        writer = prepare_input(direction, instruction, previous, target,
                               direct_to_planning=True, lyric_message_binding=binding)
        material = self.state.get("writer", {})
        if material:
            from .engine.agents.inputs import previous_lyric_outline
            supplements = deepcopy(material.get("input", {}).get("supplements", []))
            if material.get("answers"):
                supplements.append({"questions": material["questions"], "answers": material["answers"]})
            if len(json.dumps(supplements, ensure_ascii=False)) > 20000:
                raise ValueError("Prior clarification material exceeds the input budget")
            writer["input"]["supplements"] = supplements
            if previous and previous.get("music_mode") == "lyrics":
                outline = previous_lyric_outline(material)
                if outline:
                    writer["previous_lyric_outline"] = outline
        writer.setdefault("review_model_id", self.review_model_id)
        if target == "all" and previous is None:
            writer["arrangement_variety"] = arrangement_variety(uuid.uuid4(), self.recent_instruments[:12])
        return writer

    def _call(self, message, **kwargs):
        identity = hashlib.sha256(json.dumps(message, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        pending = self.state["pending"]
        if pending:
            if pending["identity"] != identity:
                raise RuntimeError("Resolve the previous operation before changing its input")
            if "result" in pending:
                return deepcopy(pending["result"])
            raise RuntimeError("Previous call has no confirmed result; automatic paid replay is blocked")
        self.state["pending"] = {"identity": identity, "stage": message.get("stage", message["operation"])}
        self.save()
        started = time.monotonic()
        try:
            result = self.gateway.invoke(message, **kwargs)
        except ProviderFailure as exc:
            self.state["pending"].update(error=exc.code, uncertain=exc.uncertain)
            self.save()
            raise
        self.state["pending"]["result"] = result
        self.state["events"].append({
            "stage": message.get("stage", message["operation"]),
            "seconds": round(time.monotonic() - started, 3),
        })
        self.save()
        return deepcopy(result)

    def _commit(self):
        self.state["pending"] = None
        self.save()

    def answer(self, text="", option=None):
        question = self.state["question"]
        if not question:
            raise ValueError("No question is waiting")
        choices = question["options"]
        if option is not None and (type(option) is not int or not 0 <= option < len(choices)):
            raise ValueError("Option index is out of range")
        if not isinstance(text, str) or len(text) > 2000 or option is None and not text.strip():
            raise ValueError("Choose an option or write up to 2000 characters")
        if self.state["phase"] == "interview":
            if len(self.state["answers"]) >= 12:
                raise ValueError("Interview answer budget exhausted")
            self.state["answers"].append({
                "id": len(self.state["answers"]) + 1, "question": question["title"],
                "option": choices[option] if option is not None else "", "text": text,
                "_guided_phase": question["phase"],
            })
        elif self.state["phase"] == "clarification":
            writer = self.state["writer"]
            value = choices[option]["value"] if option is not None else "custom"
            if text.strip():
                value = "custom"
            if len(text) > 1000:
                raise ValueError("Clarification text is limited to 1000 characters")
            writer["answers"].append({"question_id": question["id"], "option": value, "text": text})
            remaining = self.state["clarification_questions"]
            remaining.pop(0)
            self.state["question"] = remaining[0] if remaining else None
            if not remaining:
                self.state["writer_stage"] = stage_after_answers(writer)
                self.state["phase"] = "writing"
            self.save()
            return
        else:
            raise ValueError("Current phase does not accept answers")
        self.state["question"] = None
        self.save()

    def _interview(self):
        stage = self.state.get("interview_stage", "interview_guided")
        fields = ("recipient", "relationship", "occasion", "music_mode", "lyric_language",
                  "vocal_type", "intent", "expression_tone", "recipient_name", "interface_language")
        direction = {key: self.state["direction"].get(key) for key in fields}
        for field in ("relationship_custom", "occasion_custom"):
            if field in self.state["direction"]:
                direction[field] = self.state["direction"][field]
        from .engine.creations.direction import default_recipient_name
        direction["recipient_name"] = direction["recipient_name"] or default_recipient_name(
            direction["relationship"], direction["interface_language"])
        if direction["recipient"] == "self":
            direction.update(relationship=None, occasion=None, recipient_name="")
        context = {"guided_flow": True}
        if stage == "interview_guided":
            context["previous_coverage"] = {k: v for k, v in self.state["coverage"].items() if v is not None}
            if self.state.get("guided_output_issue"):
                context["guided_output_issue"] = self.state["guided_output_issue"]
        payload = {"version": 5, "input": {"direction": direction, "answers": self.state["answers"]},
                   "context": context}
        if (stage == "interview_summary_check" or self.state.get("summary_findings")
                or self.state.get("summary_format_error")) and self.state.get("summary_candidate"):
            context["summary_candidate"] = self.state["summary_candidate"]
        if stage == "interview_guided_summary" and self.state.get("summary_findings"):
            context.update(summary_fidelity_findings=self.state["summary_findings"], summary_repair_scope="whole_brief")
        if stage == "interview_guided_summary" and self.state.get("summary_format_error"):
            context["summary_format_error"] = self.state["summary_format_error"]
        try:
            result = self._call({"provider": "siliconflow", "operation": "agent_stage", "stage": stage, "payload": payload})
        except ProviderFailure as error:
            from .engine.agents.interview.guided import turn_repair_feedback
            issue = (turn_repair_feedback(error.private_output, self.state["answers"])
                     if stage == "interview_guided" and error.code == "invalid_model_schema"
                     and not error.uncertain and not self.state.get("guided_output_issue") else None)
            if issue is None:
                raise
            self.state["guided_output_issue"] = issue
            self._commit()
            return
        if stage == "interview_guided":
            coverage = checked_coverage(result["coverage"], self.state["answers"])
            for field, citation in self.state["coverage"].items():
                if citation is not None and coverage[field] is None and can_inherit_coverage(field, citation, self.state["answers"]):
                    raise ValueError("Interview dropped confirmed information")
            self.state["coverage"] = coverage
            self.state["question"] = coordinate_question(result["question"], self.state["direction"]["interface_language"])
            if result["question"] is None:
                self.state["interview_stage"] = "interview_guided_summary"
        elif stage == "interview_guided_summary":
            if set(result) == {"patches"}:
                from .engine.agents.interview.text_repair import apply_text_repair
                result = apply_text_repair(payload, result)
            try:
                result["reason"] = summary_reason(result, self.state["answers"])
            except ValueError as error:
                if str(error) != "truncated_interview_summary" or self.state["summary_repairs"] >= 2:
                    raise
                self.state["summary_candidate"] = result
                self.state["summary_format_error"] = str(error)
                self.state["summary_repairs"] += 1
                self._commit()
                return
            if self.state.get("summary_findings") and result["reason"] == self.state["summary_candidate"]["reason"]:
                raise RuntimeError("Interview summary repair did not change its content")
            self.state.pop("summary_format_error", None)
            self.state["summary_candidate"] = result
            self.state["interview_stage"] = "interview_summary_check"
        else:
            findings = summary_findings(result, self.state["summary_candidate"]["reason"], self.state["answers"])
            if findings:
                if self.state["summary_repairs"] >= 2:
                    raise RuntimeError("Interview summary failed review after two repairs")
                self.state["summary_repairs"] += 1
                self.state["summary_findings"] = result["findings"]
                self.state["interview_stage"] = "interview_guided_summary"
            else:
                self.state["direction"]["love_moment"] = self.state["summary_candidate"]["reason"]
                self.state["phase"] = "brief_ready"
        self._commit()

    def confirm_brief(self, story=None):
        if self.state["phase"] != "brief_ready":
            raise ValueError("Interview summary is not ready")
        if story is not None:
            self.state["direction"]["love_moment"] = story
        self.state["writer"] = self._prepare_writer(self.state["direction"])
        self.state.update(phase="writing", writer_stage="understanding", writer_calls=0, answers=[])
        self.save()

    def _write(self):
        writer = deepcopy(self.state["writer"])
        stage = self.state["writer_stage"]
        check_call_budget(stage, writer, self.state["writer_calls"])
        try:
            preview = self._preview if stage in {"understanding", "planning_generation", "review_craft"} else None
            result = execute_stage(stage, writer, invoke=self._call, on_preview=preview)
        except AgentProviderError as error:
            if not self._recover_writer(stage, writer, error):
                raise
            self.state["writer"] = writer
            self.state["writer_calls"] += 1
            self._commit()
            return
        next_stage, waiting = advance(stage, writer, result)
        self.state["writer"] = writer
        self.state["writer_stage"] = next_stage
        self.state["writer_calls"] += 1
        if waiting:
            self.state["phase"] = "clarification"
            self.state["clarification_questions"] = deepcopy(writer["questions"])
            self.state["question"] = self.state["clarification_questions"][0]
        elif next_stage == "completed":
            self.state["phase"] = "draft_ready"
        self._commit()

    def _preview(self, content):
        self.state["preview"] = content

    def _recover_writer(self, stage, writer, error):
        cause = error.__cause__
        if error.uncertain or not isinstance(cause, ProviderFailure) or cause.uncertain:
            return False
        from .engine.agents.context import stage_payload
        calls = self.state["writer_calls"] + 1
        if stage == "planning_generation" and not writer.get("format_repair_used") and error.code in {"invalid_model_schema", "model_output_stalled"}:
            from .engine.agents.format_repair import KEY, prepare
            check_call_budget("planning_generation", writer, calls)
            check_call_budget("review_craft", writer, calls + 1)
            flag = prepare(stage_payload(stage, writer), cause.private_output, stalled=error.code == "model_output_stalled")
            if flag is not None:
                writer.update({KEY: flag, "format_repair_used": True})
                return True
        if stage == "review_craft" and not writer.get("review_output_repair_used") and error.code == "invalid_model_schema":
            from .engine.agents.review_recovery import recoverable_review
            check_call_budget(stage, writer, calls)
            if recoverable_review(stage_payload(stage, writer), cause.private_output):
                writer.update(review_output_repair=True, review_output_repair_used=True)
                return True
        return False

    def approve(self):
        if self.state["phase"] != "draft_ready":
            raise ValueError("A reviewed draft must be ready")
        draft = self.state["writer"]["draft"]
        self.state["approved_draft"] = deepcopy(draft)
        self.state.update(approved=True, phase="approved")
        self.save()

    def revise(self, instruction, target="all"):
        if self.state["phase"] not in {"draft_ready", "approved", "complete", "music_failed"}:
            raise ValueError("Finish the active operation before revising")
        previous = deepcopy(self.state["writer"]["draft"])
        writer = self._prepare_writer(self.state["direction"], instruction, previous, target)
        self.state.setdefault("versions", []).append({
            "draft": previous, "music": self.state.get("music"),
            "music_task_id": self.state.get("music_task_id"),
        })
        self.state.update(writer=writer, writer_stage="understanding", writer_calls=0,
                          phase="writing", approved=False, question=None)
        for name in ("approved_draft", "music", "music_task_id"):
            self.state.pop(name, None)
        self.save()

    def generate(self):
        if self.state["phase"] != "approved" or not self.state["approved"]:
            raise ValueError("Approve the reviewed lyrics and music direction first")
        result = self._call({"provider": "mureka", "operation": "submit_music",
                             "revision": self.state["approved_draft"]})
        from .engine.generations.providers.mureka import normalize_task_id
        self.state["music_task_id"] = normalize_task_id(result.get("id"))
        self.state["phase"] = "music_pending"
        self._commit()

    def poll(self):
        if self.state["phase"] != "music_pending":
            raise ValueError("There is no submitted music task")
        mode = self.state["approved_draft"]["music_mode"]
        # Queries are read-only and safe to repeat after a connection failure.
        result = self.gateway.invoke({"provider": "mureka", "operation": "query_music",
                                     "kind": "instrumental" if mode == "instrumental" else "song",
                                     "task_id": self.state["music_task_id"]})
        if result.get("status") == "succeeded":
            choices = result.get("choices")
            if not isinstance(choices, list) or len(choices) != 1:
                raise RuntimeError("Expected exactly one provider result")
            self.state.update(phase="complete", music=result)
        elif result.get("status") in {"failed", "timeouted", "cancelled"}:
            self.state.update(phase="music_failed", music=result)
        self.save()
        return result.get("status")

    def run(self):
        if self.state is None:
            raise ValueError("Start a session first")
        while self.state["phase"] in {"interview", "writing"} and not self.state["question"]:
            if self.state["phase"] == "interview":
                self._interview()
            else:
                self._write()
        return self.state["phase"]
