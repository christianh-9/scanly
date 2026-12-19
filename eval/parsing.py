"""Checks that text extraction keeps hard resume layouts readable. No Gemini calls.

    server/.venv/bin/python eval/parsing.py --build   # make the PDFs (needs Chrome)
    server/.venv/bin/python eval/parsing.py           # check what reaches Gemini

A layout passes when every phrase comes out whole, each region (column, table row, job) reads in order,
and regions don't interleave. Regions may come out in any order: sidebar first or main first are both fine.
"""

import os
import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "server"))
os.environ.setdefault("GEMINI_API_KEY", "unused")  # main needs one to import; nothing is sent

import make_sample_resumes as samples  # noqa: E402

OUT = ROOT / "eval" / "parsing"

EXP = [("Backend Engineer, Fernway", "2022 – Present",
        ["Moved billing to an event queue, cutting failed charges by 60%.",
         "Wrote the on-call runbook used by all 4 backend teams."]),
       ("Software Engineer, Okra Labs", "2019 – 2022",
        ["Built the customer import pipeline handling 2M rows a night.",
         "Added contract tests between 9 services, catching breaking changes in CI."])]
SKILLS = ["Python", "Go", "PostgreSQL", "Kafka", "Kubernetes", "Terraform"]
PROJECTS = ["queue-lens: a Kafka lag dashboard with 800 GitHub stars.", "B.S. Computer Science, Rice University, 2019"]


def jobs():
    return "".join(f"<p><b>{t}</b><br>{d}</p><ul>" + "".join(f"<li>{b}</li>" for b in bs) + "</ul>" for t, d, bs in EXP)


def job_regions():
    return [[t, d, *bs] for t, d, bs in EXP]


CSS = "body{font:10.5pt Helvetica,Arial,sans-serif;margin:0} .page{padding:32px 40px} ul{margin:2px 0 6px 16px;padding:0}"

LAYOUTS = {
    "three-column": (
        "<div class=page><h1>Rosa Diaz</h1><div style='display:grid;grid-template-columns:22% 48% 26%;gap:16px'>"
        f"<div><h3>Skills</h3>{'<br>'.join(SKILLS)}</div><div><h3>Experience</h3>{jobs()}</div>"
        f"<div><h3>Projects</h3><p>{PROJECTS[0]}</p><h3>Education</h3><p>{PROJECTS[1]}</p></div></div></div>",
        [SKILLS, ["Experience", *job_regions()[0], *job_regions()[1]], PROJECTS]),
    "date-column": (
        "<div class=page><h1>Rosa Diaz</h1><table style='width:100%;border-collapse:collapse'>"
        + "".join(f"<tr><td style='width:22%;vertical-align:top;padding:4px'>{d}</td><td style='padding:4px'><b>{t}</b><ul>"
                  + "".join(f"<li>{b}</li>" for b in bs) + "</ul></td></tr>" for t, d, bs in EXP)
        + "</table></div>",
        [[d, t, *bs] for t, d, bs in EXP]),
    "icon-sidebar": (
        "<div style='display:flex'><div style='width:30%;background:#1f2937;color:#fff;padding:24px;min-height:1000px'>"
        "<h2>Rosa Diaz</h2>"
        + "".join(f"<p><svg width=10 height=10><circle cx=5 cy=5 r=5 fill=#60a5fa /></svg> {c}</p>"
                  for c in ["rosa@example.com", "(555) 402-1186", "github.com/rosadiaz"])
        + f"<h3>Skills</h3>{'<br>'.join(SKILLS)}</div><div class=page style='flex:1'><h3>Experience</h3>{jobs()}</div></div>",
        [["rosa@example.com", "(555) 402-1186", "github.com/rosadiaz", *SKILLS], ["Experience", *job_regions()[0], *job_regions()[1]]]),
    "header-footer-2-pages": (
        "<div style='position:fixed;top:0;left:0;right:0;font-size:8pt;color:#666;padding:8px 40px'>Rosa Diaz · Resume</div>"
        "<div style='position:fixed;bottom:0;left:0;right:0;font-size:8pt;color:#666;padding:8px 40px'>rosa@example.com</div>"
        "<div class=page style='padding-top:48px'><h3>Experience</h3>"
        + "".join(f"<p><b>{t} ({i})</b></p><ul>" + "".join(f"<li>{b}</li>" for b in bs) + "</ul>"
                  for i in range(1, 9) for t, _, bs in EXP[:1])
        + "</div>",
        [[f"{EXP[0][0]} ({i})" for i in range(1, 9)] + EXP[0][2]]),
    "table-layout": (
        "<div class=page><h1>Rosa Diaz</h1><table style='width:100%'>"
        f"<tr><td style='width:20%;vertical-align:top'><b>Experience</b></td><td>{jobs()}</td></tr>"
        f"<tr><td style='vertical-align:top'><b>Skills</b></td><td>{', '.join(SKILLS)}</td></tr></table></div>",
        [["Experience", *job_regions()[0], *job_regions()[1]], ["Skills", ", ".join(SKILLS)]]),
    "skills-multicolumn": (
        f"<div class=page><h1>Rosa Diaz</h1><h3>Skills</h3><ul style='column-count:3'>"
        + "".join(f"<li>{s}</li>" for s in SKILLS) + f"</ul><h3>Experience</h3>{jobs()}</div>",
        [[*SKILLS, "Experience", *job_regions()[0]]]),
    # Below, the order in the file differs from the visual order, as in PDFs from Word tables or design tools.
    # Two columns built row by row: each row holds a sidebar line and an unrelated main line.
    "row-interleaved-columns": (
        "<div class=page><h1>Rosa Diaz</h1><div style='display:grid;grid-template-columns:28% 1fr;gap:4px 20px'>"
        + "".join(f"<div>{s}</div><div>{m}</div>" for s, m in zip(SKILLS, job_regions()[0] + job_regions()[1]))
        + "</div></div>",
        [SKILLS, (job_regions()[0] + job_regions()[1])[:len(SKILLS)]]),
    # Text boxes placed absolutely, written to the file in shuffled order (like Canva exports).
    "absolute-shuffled": (
        "<div style='position:relative;height:1000px;font:10.5pt Helvetica'>"
        + "".join(f"<div style='position:absolute;left:{x}px;top:{y}px;width:{w}px'>{t}</div>"
                  for x, y, w, t in [
                      (300, 140, 440, EXP[0][2][1]), (40, 40, 600, "Rosa Diaz"), (40, 100, 200, SKILLS[0]),
                      (300, 100, 440, EXP[0][0]), (40, 160, 200, SKILLS[2]), (300, 120, 440, EXP[0][2][0]),
                      (40, 130, 200, SKILLS[1])])
        + "</div>",
        [[SKILLS[0], SKILLS[1], SKILLS[2]], [EXP[0][0], EXP[0][2][0], EXP[0][2][1]]]),
}

# the existing benchmark resumes with hard layouts
EXISTING = {
    "06-frontend-two-column": [["React / Next.js", "TypeScript", "Accessibility", "B.S. Informatics, University of Washington, 2022"],
                               ["Frontend Engineer, Cobalt Learning", "Rebuilt the course player in Next.js; Lighthouse performance from 54 to 93."]],
    "10-devops-table-skills": [["Cloud", "AWS (EKS, RDS, IAM), GCP", "Infrastructure as code", "Terraform, Pulumi, Ansible"],
                               ["DevOps Engineer, Maplewave", "Migrated 30 services to EKS with Helm and ArgoCD; deploys went from weekly to 20+ per day."]],
}


def flatten(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def check(text: str, regions: list[list[str]]) -> list[str]:
    """Problems found, or [] if the layout reads correctly."""
    text, problems, spans = flatten(text), [], []
    for region in regions:
        positions, start = [], 0
        for phrase in region:
            i = text.find(phrase, start)
            if i < 0:
                problems.append(f"missing or out of order: {phrase!r}")
                break
            positions.append(i)
            start = i + len(phrase)
        else:
            spans.append((positions[0], start, region[0]))
    spans.sort()
    for (_, end, a), (begin, _, b) in zip(spans, spans[1:]):
        if begin < end:
            problems.append(f"regions interleave: {a!r} and {b!r}")
    return problems


def build() -> None:
    OUT.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for name, (html, _) in LAYOUTS.items():
            page = Path(tmp) / f"{name}.html"
            page.write_text(f"<!doctype html><meta charset='utf-8'><style>{CSS}</style>{html}")
            samples.chrome(f"--print-to-pdf={OUT / (name + '.pdf')}", page.as_uri())
            print("wrote", name + ".pdf")


def main() -> int:
    from main import extract_text

    files = [(OUT / f"{n}.pdf", r) for n, (_, r) in LAYOUTS.items()]
    files += [(samples.OUT / f"{n}.pdf", r) for n, r in EXISTING.items()]
    passed = 0
    for path, regions in files:
        text = extract_text(path.read_bytes())
        if not text:  # scrambled text order: the backend sends the PDF itself, which Gemini reads as laid out
            passed += 1
            print("PDF  " + path.stem)
            continue
        problems = check(text, regions)
        passed += not problems
        print(("PASS " if not problems else "FAIL ") + path.stem)
        for p in problems:
            print("     " + p)
    print(f"\n{passed}/{len(files)} layouts reach Gemini readable (PASS = text in order, PDF = sent as PDF)")
    return 0 if passed == len(files) else 1


if __name__ == "__main__":
    if "--build" in sys.argv:
        build()
    sys.exit(main())
