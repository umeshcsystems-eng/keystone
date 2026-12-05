"""
Talk to Keystone's Claude assistant in the terminal.

    python -m assistant                               # chat as KEYSTONE_USER (default: umesh)
    python -m assistant --as hana                     # chat as Hana from finance
    python -m assistant --as hana "What did we bill by year?"   # one question, then exit

Needs ANTHROPIC_API_KEY in the environment. Type 'exit' to leave, 'new' to start over.
"""
import argparse
import os
import re
import sys

import keystone_about
from semantic import access

from . import agent

PINK, CYAN, YELLOW, DIM, BOLD, RESET = "\033[95m", "\033[96m", "\033[93m", "\033[2m", "\033[1m", "\033[0m"


def banner() -> None:
    rows = keystone_about.lines()
    width = max(len(r) for r in rows) + 4
    print(f"\n{PINK}╭{'─' * width}╮{RESET}")
    for i, r in enumerate(rows):
        style = BOLD + PINK if i == 0 else (DIM if r == keystone_about.DISCLAIMER else "")
        print(f"{PINK}│{RESET}  {style}{r.ljust(width - 2)}{RESET}{PINK}│{RESET}")
    print(f"{PINK}╰{'─' * width}╯{RESET}")


def show_step(step: agent.Step) -> None:
    color = CYAN if step.status == "ok" else YELLOW
    mark = "⚙" if step.status == "ok" else "✋ refused"
    print(f"  {color}{mark} {step.tool}{RESET} {DIM}{step.summary}{RESET}")


def answer_once(question: str, user: str, history: list | None) -> list:
    try:
        a = agent.ask(question, user, history, on_step=show_step)
    except access.AccessDenied as exc:
        print(f"\n  {YELLOW}Refused: {exc}{RESET}\n")
        return history or []
    text = re.sub(r"\*\*(.+?)\*\*", BOLD + r"\1" + RESET, a.text)   # **bold** -> terminal bold
    print(f"\n{text}\n")
    print(f"  {DIM}{a.model} · {len(a.steps)} tool call(s) · "
          f"{a.input_tokens + a.output_tokens:,} tokens{RESET}\n")
    return a.messages


def main() -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")       # box characters on Windows consoles
    except AttributeError:
        pass
    ap = argparse.ArgumentParser(prog="python -m assistant")
    ap.add_argument("question", nargs="?", help="ask one question and exit")
    ap.add_argument("--as", dest="user", default=os.getenv("KEYSTONE_USER", "umesh"))
    ap.add_argument("--model", help=f"Claude model (default {agent.MODEL})")
    args = ap.parse_args()
    if args.model:
        agent.MODEL = args.model
    if not os.getenv("ANTHROPIC_API_KEY"):
        sys.exit("  ANTHROPIC_API_KEY is not set. See the Step 6 notes in docs/step6-assistant.md.")

    banner()
    try:
        p = agent.load_principal(args.user)
    except access.AccessDenied as exc:
        sys.exit(f"\n  {YELLOW}Refused: {exc}{RESET}\n")
    print(f"  Signed in as {BOLD}{p.display_name}{RESET} · role {p.role} · "
          f"models: {', '.join(sorted(p.models))}\n")

    if args.question:
        answer_once(args.question, args.user, None)
        return

    print(f"  {DIM}Ask about Ridgeway's jobs, hours, purchasing, billing or margins. "
          f"'new' starts over, 'exit' quits.{RESET}\n")
    history: list = []
    while True:
        try:
            q = input(f"{PINK}you ›{RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not q:
            continue
        if q.lower() in {"exit", "quit"}:
            break
        if q.lower() == "new":
            history = []
            print(f"  {DIM}(new conversation){RESET}\n")
            continue
        history = answer_once(q, args.user, history)


if __name__ == "__main__":
    main()
