from pathlib import Path
from src.provenance.manifest import read_input


def explain(job):
    actions = read_input(job.record, Path(__file__).with_name("actions.json"))
    gate = job.gate
    feedback = gate["feedback"] = []
    details = {f["message"]: f for f in job.findings}
    for reason in gate["failures"]:
        item = details.get(reason, {})
        key = item.get(
            "check", gate["checks_run"][-1] if gate["checks_run"] else "input"
        )
        consequence, action = actions.get(key, actions["default"])
        feedback.append(
            dict(
                check=key,
                cause=reason,
                consequence=consequence,
                action=action,
                state=item.get("state"),
                interface=item.get("interface"),
            )
        )
    gate["disposition"] = (
        "Declared checks passed. Expert review and physical testing remain pending."
        if gate["verdict"] == "PASS"
        else "Resolve the findings and rerun before signoff."
    )
