"""Bundle recorded examples into one interactive, network-independent HTML file."""

from base64 import b64encode
import gzip
from html import escape
import json
from pathlib import Path

from .worker import inspect, preview, resolve_model
from src.provenance.run import Run

WEB = Path(__file__).parent / "web"
DIST = WEB / "dist"


def encode(value):
    return b64encode(
        gzip.compress(json.dumps(value, allow_nan=False).encode())
    ).decode()


def export():
    output = Path("build/gui/RealityCAD.html")
    output.parent.mkdir(exist_ok=True, parents=True)
    with Run("manifests/runs", WEB / "index.html") as job:
        job.gate["skipped"]["live simulation"] = (
            "Read-only archive of linked geometry runs"
        )
        job.gate["limits"].append(
            "Export success alone cannot establish geometry or physical safety."
        )
        archive = {}
        for key in (
            "baseline",
            "cross_module_interference",
            "floating_module",
            "blocked_access",
        ):
            with job.stage(key):
                path = resolve_model(key)
                job.fingerprint(path)
                scene = preview(path)
                report = inspect(path, "geometry")
                expected = "PASS" if key == "baseline" else "FAIL"
                if report["record"]["gate"]["verdict"] != expected:
                    raise ValueError(f"Unexpected example result for {key}")
                job.record.setdefault("examples", {})[key] = report["record"]["run_id"]
                archive[key] = {"open": encode(scene), "gate": encode(report)}
        with job.stage("package"):
            html = (WEB / "index.html").read_text()
            css = (DIST / "app.css").read_text()
            for font in DIST.glob("*.woff2"):
                css = css.replace(
                    "./" + font.name,
                    "data:font/woff2;base64," + b64encode(font.read_bytes()).decode(),
                )
            js = (DIST / "app.js").read_text().replace("</script", r"<\/script")
            licenses = "\n".join(
                (WEB / "node_modules" / name / "LICENSE").read_text()
                for name in ("three", "lucide", "@fontsource-variable/inter")
            )
            html = html.replace(
                '<link rel="stylesheet" href="/app.css" />', f"<style>{css}</style>"
            )
            html = html.replace('<script src="/app.js" defer></script>', "")
            html = html.replace(
                "</body>",
                f"<pre hidden>{escape(licenses)}</pre>"
                f"<script>window.realityArchive={json.dumps(archive)};</script>"
                f"<script>{js}</script></body>",
            )
            output.write_text(html)
            job.record["archive_sha256"] = job.fingerprint(output)
        job.gate.update(verdict="PASS", failures=[])
    return output.resolve()


if __name__ == "__main__":
    print(export())
