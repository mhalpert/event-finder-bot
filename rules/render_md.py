#!/usr/bin/env python3
"""Regenerate rules/bot_rules.md from rules/defaults.json (run after editing defaults.json)."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
d = json.loads((HERE / "defaults.json").read_text())
CAT = [("anti_job", "Anti-jobs (hold in every mode, whoever asks)"), ("operating", "Operating rules"), ("confirmation", "What counts as confirmed"),
       ("source", "Sources"), ("registration", "Registration"), ("scoring", "Scoring knobs"), ("records", "Records")]
out = ["# Bot rules", "",
       "Every rule the bot follows, in plain words. This file is generated from `rules/defaults.json` (run `python3 rules/render_md.py` after editing it).",
       "`python3 db.py seed` copies the defaults into the database tables `bot_rules`, `planning_rules`, `preferences` and `bot_mode`.",
       "Words in {BRACES} are filled from `config/settings.json` at seed time. After that, the database is the source of truth: tell the bot a new rule and it saves it with `db.set_bot_rule`, `db.set_planning_rule` or `db.add_preference` (every change is logged). The \"how this bot works\" Page shows the live rules.", "",
       "## Modes (bot_mode)", "", "Every capability starts in `dry_run`. Only the owner switches one to `live`, in their own words in chat. A per-event \"register me\" always authorizes that one registration.", "",
       "| Capability | Default | Covers |", "|---|---|---|"]
for k, (m, note) in d["bot_mode"].items():
    out.append(f"| {k} | {m} | {note} |")
out += ["", "## Planning rules (planning_rules)", "", "| Key | Default | Meaning |", "|---|---|---|"]
for k, (v, note) in d["planning_rules"].items():
    out.append(f"| {k} | {v} | {note} |")
out += ["", "## Starting taste (preferences)", "", "Weight 1 is mild, 3 is strong. The owner's feedback is added over time and beats these.", "", "| Kind | Dimension | Value | Weight |", "|---|---|---|---|"]
for kind, dim, val, w, note in d["preferences"]:
    out.append(f"| {kind} | {dim} | {val} | {w} |")
for cat, title in CAT:
    out += ["", f"## {title}", ""]
    for key, c, rule in d["bot_rules"]:
        if c != cat: continue
        if isinstance(rule, str):
            out.append(f"- **{key}**: {rule}")
        else:
            out.append(f"- **{key}**: `" + json.dumps(rule, ensure_ascii=False)[:600] + "`")
out.append("")
(HERE / "bot_rules.md").write_text("\n".join(out))
print("wrote", HERE / "bot_rules.md")
