#!/usr/bin/env python3
"""Skills this OS learned and that wait for the member's yes.

    scripts/ai-verse python scripts/learned-skills.py list
    scripts/ai-verse python scripts/learned-skills.py show <skill or proposal>
    scripts/ai-verse python scripts/learned-skills.py approve <skill or proposal>
    scripts/ai-verse python scripts/learned-skills.py reject <skill or proposal> [--reason "..."]
    scripts/ai-verse python scripts/learned-skills.py undo <proposal>

The AI-Verse Skills provider owns every proposal and every change. This only asks it, in plain
words, through the same host adapter /learn uses. Run approve only after the member said yes to
that exact skill.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from ai_verse_host_adapter import AdapterError, AIverseOSHost, _node  # noqa: E402

FINAL = {"applied", "rejected", "quarantined"}
READY = "Waiting for your yes"
STATES = {
    "candidate": "Unfinished: it has no skill text yet, so it cannot be switched on",
    "proposal": "Saved, not checked yet. Approving it runs the check first",
    "evaluating": "The check was interrupted. Approving it runs the check again",
    "pending_approval": READY,
    "auto_eligible": READY,
}


class Problem(Exception):
    """A plain sentence for the member."""


class LearnedSkills:
    def __init__(self, host):
        self.host = host

    def owner(self, *args):
        if self.host.skills_entrypoint is None:
            raise Problem("The AI-Verse Skills part is not connected to this OS, so there are no learned skills to show. "
                          "Run the AI-Verse installer again to connect it.")
        result = self.host._run_skills_owner_cli([*args, "--json"], "Skills " + " ".join(args[:2]))
        if isinstance(result, dict) and result.get("owner_refused"):
            raise Problem(plain(result.get("reason", "")))
        return result

    def proposals(self):
        # The owner prints a list here; the adapter's own reader accepts objects only.
        if self.host.skills_entrypoint is None:
            self.owner()
        folder = self.host.skills_root / ".aiverse" / "learning" / "proposals"
        rows = []
        if folder.is_dir() and not folder.is_symlink():
            for item in sorted(folder.iterdir()):
                if item.is_dir() and not item.is_symlink() and (item / "proposal.json").is_file():
                    rows.append(self.owner("proposals", "inspect", item.name))
        return sorted(rows, key=lambda row: str(row.get("created_at", "")))

    def waiting(self):
        return [row for row in self.proposals() if row.get("state") not in FINAL]

    def find(self, name, rows):
        exact = [row for row in rows if row.get("proposal_id") == name]
        if exact:
            return exact[0]
        same = [row for row in rows if skill_name(row) == name]
        if len(same) == 1:
            return same[0]
        if same:
            ids = "\n".join(f"  {row['proposal_id']}  (from {day(row)})" for row in same)
            raise Problem(f'There are {len(same)} versions of "{name}" waiting. Name one, the newest is last:\n{ids}')
        raise Problem(f'No learned skill called "{name}" was found. Run list to see what is waiting.')

    def text(self, row):
        path = self.host.skills_root / ".aiverse" / "learning" / "proposals" / row["proposal_id"] / "candidate" / "SKILL.md"
        try:
            if path.is_symlink():
                return ""
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            return ""

    def view(self, row, rows=()):
        older = [other["proposal_id"] for other in rows
                 if other is not row and skill_name(other) == skill_name(row)]
        return {
            "id": row["proposal_id"], "skill": skill_name(row), "state": row.get("state"),
            "what_it_does": description(self.text(row)) or row.get("summary", ""),
            "kind": "new skill" if row.get("kind") == "create" else "change to a skill you have",
            "where": where(row), "learned_on": day(row),
            "status": STATES.get(row.get("state"), str(row.get("state"))),
            "warnings": warnings(row), "other_versions": older,
        }

    def approve(self, row):
        state = row.get("state")
        if state == "applied":
            return {"state": "already-on", "proposal": row}
        if state in {"rejected", "quarantined"}:
            raise Problem(f'"{skill_name(row)}" was {"turned down" if state == "rejected" else "stopped by the safety check"} '
                          "before, so it cannot be switched on. Use /learn or /skill to make a new version.")
        if state == "candidate":
            raise Problem(f'"{skill_name(row)}" has no skill text yet, so it cannot be switched on. Use /learn to finish it.')
        if state != "pending_approval":
            row = self.owner("proposals", "evaluate", row["proposal_id"])
        if row.get("state") == "quarantined":
            reason = row.get("quarantine_reason")
            raise Problem(f'"{skill_name(row)}" was not switched on. ' + (
                "The skill it changes was updated in the meantime. Use /learn to make the change again."
                if reason == "target-changed" else
                "The safety check found something risky in it: " + findings(row)))
        row = self.owner("proposals", "apply", row["proposal_id"], "--approved-by", "member")
        if row.get("state") != "applied":
            raise Problem(f'"{skill_name(row)}" was not switched on (state: {row.get("state")}).')
        listing = None
        member = row.get("member_import")
        if isinstance(member, dict):
            listing = self.host._refresh_member_skill_listing(scope(row), member)
        return {"state": "on", "proposal": row, "chat_listing": listing}

    def refresh_chat_list(self):
        """After an undo, take the skill out of the two lists the chat apps read."""
        sync = self.host._safe_repo_file("scripts/sync-my-skills.mjs", "member skill listing")
        done = subprocess.run([_node(), str(sync), "--json", "--local-skills-root", str(self.host.local_skills_root)],
                              cwd=self.host.root, text=True, encoding="utf-8", capture_output=True, timeout=60)
        return done.returncode == 0


def plain(reason):
    text = " ".join(str(reason).split())
    if "portability review" in text:
        return ("This skill was not switched on yet: nobody has confirmed that it works outside the project it came from. "
                "The draft is kept. Next: read it for names, folders or private details of one project, then use /learn to "
                "save it again as reusable, or save it inside that project.")
    if "Maximum pending" in text:
        return "Too many learned skills are waiting. Approve or reject some of them first."
    if "already exists" in text:
        return "You already have a skill with this name, so this one was not switched on. Reject it, or give it a new name with /learn."
    for prefix in ("ERROR:", "error:", "RuntimeError:"):
        if text.startswith(prefix):
            text = text[len(prefix):].strip()
    return "The Skills part refused: " + (text[:400] or "it gave no reason")


def skill_name(row):
    return str(row.get("skill_id") or row.get("target_skill_id") or row.get("proposal_id"))


def scope(row):
    value = row.get("scope") if isinstance(row.get("scope"), dict) else {}
    if value.get("aiverse_scope"):
        return value["aiverse_scope"]
    return "workspace:" + value["workspace_id"] if value.get("workspace_id") else "operator"


def where(row):
    value = scope(row)
    return "every project" if value == "operator" else "project " + value.split(":", 1)[-1]


def day(row):
    return str(row.get("created_at", ""))[:10]


def description(text):
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return ""
    for index, line in enumerate(lines[1:60], 1):
        if line.strip() == "---":
            break
        if line.startswith("description:"):
            value = line.split(":", 1)[1].strip()
            if value in {"", "|", ">", "|-", ">-"}:
                parts = []
                for more in lines[index + 1:index + 12]:
                    if not more.startswith((" ", "\t")):
                        break
                    parts.append(more.strip())
                value = " ".join(parts)
            return value.strip("\"'")[:600]
    return ""


def findings(row):
    security = (row.get("evaluation") or {}).get("security") or {}
    names = [str(f.get("message") or f.get("rule") or f.get("code") or f) if isinstance(f, dict) else str(f)
             for f in security.get("findings", [])]
    return "; ".join(names[:5])[:400] or "no details were given"


def warnings(row):
    result = []
    evaluation = row.get("evaluation") if isinstance(row.get("evaluation"), dict) else {}
    nearest = (evaluation.get("dedup") or {}).get("nearest") or []
    if nearest:
        result.append(f"It is close to a skill you already have: {nearest[0].get('id')}")
    if (evaluation.get("security") or {}).get("status") not in {None, "pass"}:
        result.append("The safety check flagged: " + findings(row))
    if row.get("requested_capabilities") or row.get("requested_dependencies"):
        result.append("It asks for extra tools or programs")
    if row.get("requires_connection") or row.get("requires_credential"):
        result.append("It needs a connected account")
    return result


def describe(item):
    lines = [f"{item['skill']}  ({item['kind']}, for {item['where']}, learned {item['learned_on']})",
             f"  What it does: {item['what_it_does'] or 'no description was written'}",
             f"  {item['status']}."]
    lines += [f"  Note: {text}." for text in item["warnings"]]
    if item["other_versions"]:
        lines.append(f"  Another version is also waiting: {', '.join(item['other_versions'])}.")
    lines.append(f"  Number: {item['id']}")
    return "\n".join(lines)


def main(argv=None, host=None):
    parser = argparse.ArgumentParser(description="Skills this OS learned and that wait for your yes.")
    parser.add_argument("--root", default=str(Path(__file__).resolve().parents[1]))
    parser.add_argument("--json", action="store_true")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    for name in ("show", "approve", "reject", "undo"):
        command = commands.add_parser(name)
        command.add_argument("skill")
        if name == "reject":
            command.add_argument("--reason", default="")
    args = parser.parse_args(argv)
    try:
        owner = LearnedSkills(host or AIverseOSHost(Path(args.root)))
        if args.command == "list":
            rows = owner.waiting()
            items = [owner.view(row, rows) for row in rows]
            result = {"waiting": items}
            text = ("No learned skills are waiting for you." if not items else
                    f"{len(items)} learned skill{'s' if len(items) != 1 else ''} waiting for you. Nothing is switched on until you say yes.\n\n"
                    + "\n\n".join(describe(item) for item in items)
                    + "\n\nSay which to approve or reject, or ask to read one first.")
        elif args.command == "show":
            rows = owner.waiting()
            row = owner.find(args.skill, rows)
            item = owner.view(row, rows)
            result = {**item, "skill_md": owner.text(row)}
            text = describe(item) + "\n\n" + (result["skill_md"] or "No skill text was saved with this one.")
        elif args.command == "approve":
            everything = owner.proposals()
            waiting = [row for row in everything if row.get("state") not in FINAL]
            named = [row for row in everything if row.get("proposal_id") == args.skill]
            row = owner.find(args.skill, named or waiting)
            done = owner.approve(row)
            others = [other["proposal_id"] for other in waiting
                      if other["proposal_id"] != row["proposal_id"] and skill_name(other) == skill_name(row)]
            result = {"state": done["state"], "id": row["proposal_id"], "skill": skill_name(row),
                      "chat_listing": done.get("chat_listing"), "other_versions": others}
            text = (f'"{skill_name(row)}" is already on.' if done["state"] == "already-on" else
                    f'"{skill_name(row)}" is on. Start a new chat to use it.')
            listing = done.get("chat_listing") or {}
            if listing.get("state") == "pending":
                text += f"\nIt is saved, but it is not in the chat's skill list yet: {listing.get('reason')}"
            if others:
                text += f"\nAnother version of it is still waiting: {', '.join(others)}. Reject it if you do not need it."
            if done["state"] == "on":
                text += f"\nTo switch it off again: undo {row['proposal_id']}"
        elif args.command == "reject":
            row = owner.find(args.skill, owner.waiting())
            owner.owner("proposals", "reject", row["proposal_id"], "--reason", args.reason)
            result = {"state": "rejected", "id": row["proposal_id"], "skill": skill_name(row)}
            text = f'"{skill_name(row)}" was turned down and will not be switched on. Nothing you already had changed.'
        else:
            row = owner.find(args.skill, [r for r in owner.proposals() if r.get("state") == "applied"])
            if row.get("rolled_back_at"):
                raise Problem(f'"{skill_name(row)}" was already switched off.')
            owner.owner("proposals", "rollback", row["proposal_id"])
            result = {"state": "off", "id": row["proposal_id"], "skill": skill_name(row)}
            text = f'"{skill_name(row)}" is switched off again.'
            result["chat_listing_refreshed"] = owner.refresh_chat_list()
            if not result["chat_listing_refreshed"]:
                text += "\nThe chat's skill list could not be refreshed. Run: scripts/ai-verse node scripts/sync-my-skills.mjs"
    except (Problem, AdapterError, OSError, subprocess.TimeoutExpired) as error:
        message = str(error)
        if args.json:
            print(json.dumps({"state": "refused", "reason": message}, ensure_ascii=False, indent=2))
        else:
            print(message, file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
