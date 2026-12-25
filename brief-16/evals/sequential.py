"""Replays the stopping rule over result rows in the planned order.

The live suite and the analysis both use this function, so an interrupted and resumed run reaches the
same b, c and E as an uninterrupted one, whatever the order of the rows in the file.
"""
from evalstats import decide, e_value


class MissingAnswer(ValueError):
    """A task inside the used part of the planned order has no answer for one arm."""


def replay(rows, order, look_every, first=("A", 1), second=("B", 1)) -> dict:
    """b counts tasks where only `second` is correct, c where only `first` is.

    `first` and `second` are (arm, trial_no). The replay ends at the first look that decides, or
    before the first task without both answers. Rows of later tasks are ignored.
    """
    correct = {(r["task_id"], r["arm"], r["trial_no"]): r["is_correct"] for r in rows}
    b = c = used = 0
    decision = "continue"
    for used, task in enumerate(order, start=1):
        one, two = correct.get((task, *first)), correct.get((task, *second))
        if one is None or two is None:
            later = [t for t in order[used:] if (t, *first) in correct and (t, *second) in correct]
            if later:
                raise MissingAnswer(f"task {task} at position {used} has no pair of answers")
            used -= 1
            break
        b += two and not one
        c += one and not two
        if used % look_every == 0:
            decision = decide(b, c, used)
            if decision != "continue":
                break
    return {
        "tasks_used": used,
        "tasks_planned": len(order),
        "b": int(b),
        "c": int(c),
        "e_value": e_value(int(b), int(c)),
        "decision": decision,
    }
