"""Checklist engine: typed models of checklist.types.ts, item index by id, conditionalAction visibility,
required-task logic, and assembly of the FilledChecklist. Rules: .claude/skills/checklist-schema/SKILL.md. Task A2.
Item values come from `copilot.fusion.draft_for_item` (claims -> part ids + status), never from raw model output."""
