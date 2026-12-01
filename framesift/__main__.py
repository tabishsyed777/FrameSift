import argparse
import json
import os
import sys
import tempfile
from pathlib import Path

from .core import Agent, BACKGROUND, Case, FormatError

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def load(path):
    def no_duplicates(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise FormatError(f"Duplicate JSON field {key!r}")
            result[key] = value
        return result
    with path.open(encoding="utf-8") as source:
        return json.load(source, object_pairs_hook=no_duplicates)


def write_report(path, report):
    # Publish a complete file exclusively, even when two reviewers race.
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", encoding="utf-8",
                                         delete=False) as out:
            temp = Path(out.name)
            json.dump(report, out, indent=2, ensure_ascii=False)
            out.write("\n")
        os.link(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def review(agent, ask):
    while step := agent.next():
        print(f"{step['kind'].capitalize()} frame {step['frame']} "
              f"({len(agent.live)} possible timelines)")
        try:
            answer = ask(step["frame"])
        except (EOFError, KeyboardInterrupt):
            print("\nReview interrupted.")
            result = agent.report()
            result["status"] = "interrupted"
            return result
        try:
            agent.observe(None if answer == "@skip" else answer)
        except FormatError as error:
            print(error, file=sys.stderr)
            continue
        print(f"  {answer} -> {len(agent.live)} remaining")
    return agent.report()


def main(argv=None):
    parser = argparse.ArgumentParser(description="Diagnose action annotation timing.")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("demo", "review"):
        sub = commands.add_parser(name)
        if name == "review":
            sub.add_argument("case", type=Path)
        sub.add_argument("--budget", type=int, default=12, help="Maximum frame reviews (1-256)")
        sub.add_argument("--report", type=Path, help="Create a new JSON audit and proposal")
    args = parser.parse_args(argv)
    try:
        if args.report is not None and args.report.exists():
            raise FormatError(f"Report path already exists: {args.report}")
        is_demo = args.command == "demo"
        case_path = EXAMPLES / "pick_place.json" if is_demo else args.case
        config = load(case_path)
        agent = Agent(Case.parse(config), args.budget)
        if is_demo:
            key = load(EXAMPLES / "reviewer_key.json")

            def ask(frame):
                return next((s["label"] for s in key if s["start"] <= frame < s["end"]), BACKGROUND)
        else:
            print("Inspect the requested zero-based frame in your video viewer.")
            print("Labels:", ", ".join(agent.labels), "| @skip = cannot tell")

            def ask(frame):
                return input("Observed action> ").strip()

        result = review(agent, ask)
        result["case"] = config
        result["reviewer"] = "fixture" if is_demo else "human"
        print(f"Result: {result['status']} after {len(result['history'])} reviews")
        if result["status"] == "confirmed":
            print("Timing change:", "yes" if result["changed"] else "no")
            print("Compatible transforms:", json.dumps(result["explanations"]))
            print("Proposed segments:", json.dumps(result["proposed_segments"]))
        if args.report:
            write_report(args.report, result)
            print(f"Saved {args.report}")
        return 0 if result["status"] == "confirmed" else 1
    except (ValueError, OSError, RecursionError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
