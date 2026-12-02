"""A local terminal interface over the same resumable Python workflow."""
import argparse
import json
from pathlib import Path
import sys
import time

from .workflow import SongWorkflow
from .storage import session_lock
from .gateway import ProviderFailure


def show(workflow):
    state = workflow.state
    if not state:
        print("No session. Start with --input examples/story.json.")
        return
    print(f"Phase: {state['phase']}")
    if question := state.get("question"):
        print(question["title"])
        for index, item in enumerate(question["options"]):
            print(f"  {index + 1}. {item if isinstance(item, str) else item['label']}")
        print("Reply with answer --option NUMBER, --text YOUR_WORDS, or both.")
    if state["phase"] == "brief_ready":
        print(state["direction"]["love_moment"])
        print("Review this brief, then use confirm-brief.")
    if state["phase"] == "draft_ready":
        draft = state["writer"]["draft"]
        print(draft.get("song_title", ""))
        print(draft.get("lyrics") or "(instrumental)")
        print(draft["music_prompt"])
        print("Review the lyrics and music direction, then use approve.")
    if state.get("music_task_id"):
        print(f"Music task: {state['music_task_id']}")
    if state["phase"] == "complete":
        for choice in state["music"].get("choices", []):
            print(choice.get("url") or choice.get("audio_url") or choice.get("song_url") or "")
        print(f"Private checkpoint: {workflow.path}")


def wait_for_music(workflow, timeout):
    deadline = time.monotonic() + timeout
    while workflow.state["phase"] == "music_pending":
        try:
            print(f"Music status: {workflow.poll()}", flush=True)
        except ProviderFailure as error:
            if not error.uncertain:
                raise
            print("Music query temporarily unavailable; retrying the saved task.", flush=True)
        remaining = deadline - time.monotonic()
        if remaining <= 0 or workflow.state["phase"] != "music_pending":
            break
        time.sleep(min(12, remaining))


def main():
    parser = argparse.ArgumentParser(description="Turn a personal story into a reviewed song.")
    parser.add_argument("--session", default="runs/my-song", help="Private directory for one creative session")
    commands = parser.add_subparsers(dest="command", required=True)
    start = commands.add_parser("start")
    start.add_argument("--input", required=True, type=Path, help="Direction JSON file")
    start.add_argument("--interview", action="store_true")
    answer = commands.add_parser("answer")
    answer.add_argument("--text", default="")
    answer.add_argument("--option", type=int, help="One-based option number")
    revise = commands.add_parser("revise")
    revise.add_argument("--instruction", required=True)
    revise.add_argument("--target", choices=("all", "lyrics", "prompt"), default="all")
    brief = commands.add_parser("confirm-brief")
    brief.add_argument("--story-file", type=Path)
    for command in ("continue", "approve", "generate", "status"):
        commands.add_parser(command)
    wait = commands.add_parser("wait")
    wait.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    try:
        with session_lock(args.session) as directory:
            workflow = SongWorkflow(directory)
            if args.command == "start":
                workflow.start(json.loads(args.input.read_text()), interview=args.interview)
                workflow.run()
            elif workflow.state is None:
                raise ValueError("Session does not exist")
            elif args.command == "answer":
                workflow.answer(args.text, None if args.option is None else args.option - 1)
                workflow.run()
            elif args.command == "confirm-brief":
                workflow.confirm_brief(args.story_file.read_text() if args.story_file else None)
                workflow.run()
            elif args.command == "continue":
                workflow.run()
            elif args.command == "revise":
                workflow.revise(args.instruction, args.target)
                workflow.run()
            elif args.command == "approve":
                workflow.approve()
            elif args.command == "generate":
                workflow.generate()
            elif args.command == "wait":
                wait_for_music(workflow, args.timeout)
            show(workflow)
        return 0
    except (ValueError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
