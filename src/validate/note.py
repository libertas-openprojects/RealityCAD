"""Render only recorded observations. An absent note bars nomination."""

from hashlib import sha256
from pathlib import Path
from .credibility import CONFIDENCE, POLICY


def attach(job):
    record = job.record
    fem = record["fem"]
    spec = fem.get("request", {})
    gate = job.gate
    status = (
        "Verified for declared decision" if gate["verdict"] == "PASS" else "Incomplete"
    )
    lines = [
        f"# Structural V&V — {status}",
        "",
        f"Candidate {record['design_version']} · {record['timestamp']}",
        f"Run {record['run_id']} · revision {record['software']['revision']}",
        f"Author {spec.get('author', 'unavailable')} · {spec.get('criticality', 'unrated')}",
        "",
        *record["assumptions"],
        "",
        "## Numerical evidence",
        "",
        "Source — linked solver jobs in this run and " + POLICY["source"],
        CONFIDENCE,
        "No measurement correlation.",
        "",
    ]
    for name, rows in fem["history"].items():
        score = fem["credibility"][name]
        lines.extend([f"### {name}", "", score["status"], ""])
        for row in rows:
            lines.append(
                f"- {row['length']} mm · {row['nodes']} nodes · job {row['job']}"
            )
            key = row["quantity"]
            for k in (key, key + "/critical_MPa", key + "/factor"):
                q = record["results"]["quantities"].get(k)
                u = record["results"]["uncertainty"].get(k)
                if q and u:
                    lines.append(
                        f"  - {k} = {q['value']} {q['units']} [{u['lower']}, {u['upper']}]"
                    )
        if "change" in score:
            lines.append(
                f"Finest change {score['change']:.5%} vs {score['threshold']:.2%}. "
                f"Required factor {score['floor']} at {score['reference_MPa']} MPa."
            )
        elif "deviation" in score["evidence"]:
            lines.append(f"Analytic deviation {score['evidence']['deviation']:.5%}.")
    lines += [
        "",
        "## Limits and unresolved work",
        "",
        *gate["failures"],
        *gate["limits"],
        *[f"{k} — {v}" for k, v in gate["skipped"].items()],
    ]
    path = Path(job.output) / (record["run_id"] + ".md")
    data = ("\n\n".join(lines) + "\n").encode()
    path.write_bytes(data)
    fem["note"] = {"path": path.name, "sha256": sha256(data).hexdigest()}
