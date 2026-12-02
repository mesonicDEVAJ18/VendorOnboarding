"""The vertical stage rail (#62): six stages and the decision, as one progress line.

Shared by the team step-through and the vendor status page so both draw progress the
same way. Each step is a dict the ``components/stage_rail.html`` template renders:

    index      0–5 for stages, 6 for the decision
    counter    "4/6" (mono); empty for the decision
    name       "Cross-field" / "Decision"
    node       pass · na · warn · fix · review · reject · checked · waiting · none · decided
               (na: every check at the stage was not applicable, #92)
    label      the outcome text on the right ("Review", "Waiting", …)
    note       one line under the name
    messages   vendor-facing fix/warn messages (status page only). Not "items": a template
               lookup of a missing "items" key falls through to dict.items().
    href       a link to select the step (step-through only)
    status     the decision's status, for its pill (decision step only)

``finish(steps, cursor=, selected=)`` adds ``reached`` (the line is drawn up to here),
``linked`` (the segment below this step is filled), ``ahead`` (after the cursor: muted)
and ``current`` (the selected step).
"""

DECISION = 6

# Nodes the line passes through. A stage that is still waiting stops the line there.
PASSABLE = frozenset({"pass", "na", "warn", "fix", "review", "reject", "checked", "none", "decided"})


def finish(steps: list[dict], *, cursor: int = DECISION, selected: int | None = None) -> list[dict]:
    """Mark how far the line reaches (up to ``cursor``) and which step is selected."""
    reached = True
    for step in steps:
        reached = reached and step["node"] in PASSABLE and step["index"] <= cursor
        step["reached"] = reached
        step["ahead"] = step["index"] > cursor
        step["current"] = step["index"] == selected
    for this, below in zip(steps, steps[1:]):
        this["linked"] = this["reached"] and below["reached"]
    steps[-1]["linked"] = False
    return steps


def stage_node(view) -> str:
    """The node state of an engine.StageView: its worst outcome, waiting, or none."""
    if not view.has_checks:
        return "none"
    if view.outcome is None:
        return "waiting"
    return view.outcome
