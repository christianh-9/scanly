"""Eval cases: synthetic resumes, jobs, and what Scanly should (and shouldn't) say about each.

    server/.venv/bin/python eval/cases.py     # builds the PDFs (needs Chrome, like make_sample_resumes.py)

Resumes 01-11 come from scripts/make_sample_resumes.py. Resumes 12-17 each have one planted problem.
Score ranges are my judgement of what a fair review gives, not ground truth. Keep them wide.
"""

import re
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import make_sample_resumes as samples  # noqa: E402
from make_sample_resumes import CSS, jobs_html, p, single_column  # noqa: E402

SAMPLES = ROOT / "scripts" / "sample_resumes"
PLANTED = ROOT / "eval" / "resumes"

# A problem counts as flagged when an "improve" tip (title or explanation) matches its pattern.
ISSUES = {
    "missing_metrics": r"quantif|metric|numbers?\b|measurable|percent|figures|scale of",
    "vague_bullets": r"vague|specific|responsible for|action verb|weak verb|passive|generic (bullet|description)",
    "missing_skill": r"(?-i:(?<!^)(?<![.!?] )\bGo\b)|golang|kubernetes|k8s",  # "Go" mid-sentence only, not "Go further"
    "spelling": r"typo|spell|grammar|proofread|misspel",
    "formatting": r"paragraph|dense|wall of text|skim|scannab|readab|into bullets|use bullet",
    "missing_contact": r"contact|e-?mail|phone",
    "generic_summary": r"objective|summary|generic|clich|buzzword|fluff",
}

JOBS = {
    "fullstack": ("Software Engineer",
                  "We are hiring a software engineer to build web applications with React, TypeScript and Python. "
                  "You will design APIs, write tests, and work with product and design to ship features."),
    "backend_go": ("Backend Engineer (Go)",
                   "Build distributed backend services in Go running on Kubernetes. Requirements: 4+ years of backend "
                   "experience, strong Go, Kubernetes, PostgreSQL, gRPC, and experience operating high-traffic systems."),
    "frontend": ("Frontend Engineer",
                 "Build accessible, fast user interfaces with React and TypeScript. Experience with design systems, "
                 "web performance, testing (Jest, Playwright) and accessibility (WCAG) required."),
    "data": ("Data Analyst",
             "Analyze product and sales data with SQL and Python. Build dashboards in Tableau, model data with dbt, "
             "and design and evaluate A/B tests with stakeholders."),
    "design": ("Product Designer",
               "Design end-to-end product experiences. Strong Figma, prototyping, user research, design systems, "
               "and a portfolio showing measurable impact."),
    "devops": ("DevOps Engineer",
               "Own our cloud platform on AWS. Kubernetes, Terraform, CI/CD, observability (Prometheus, Grafana), "
               "and on-call experience required."),
    "none": ("", ""),
}

PLANTED_RESUMES = [
    ("12-no-metrics-swe", {
        "name": "Chris Lee", "contact": "chris.lee@example.com · (555) 410-2231 · github.com/chrislee · Raleigh, NC",
        "sections": [
            ("Experience", jobs_html([
                ("Software Engineer", "Tidewater Software", "2022 – Present", [
                    "Built React and TypeScript features for the customer portal.",
                    "Designed REST APIs in Python and FastAPI for the billing team.",
                    "Improved page load times by optimizing database queries.",
                    "Wrote unit and integration tests for new services."]),
                ("Software Engineering Intern", "Pinecrest Labs", "Summer 2021", [
                    "Developed internal tools in Python to automate reporting."])])),
            ("Skills", p("TypeScript, React, Python, FastAPI, PostgreSQL, Docker, Git, pytest, Jest")),
            ("Education", p("B.S. Computer Science, NC State University, 2022")),
        ]}),
    ("13-python-backend-no-go", {
        "name": "Hannah Cole", "contact": "hannah.cole@example.com · (555) 772-0915 · Boston, MA",
        "sections": [
            ("Experience", jobs_html([
                ("Backend Engineer", "Harborview Health", "2020 – Present", [
                    "Built Django and Celery services processing 1.2M patient messages a month.",
                    "Cut p95 API latency from 900 ms to 220 ms with query tuning and Redis caching.",
                    "Led the move from Heroku to AWS ECS, saving $6k a month."])])),
            ("Skills", p("Python, Django, Celery, PostgreSQL, Redis, AWS ECS, Docker, REST")),
            ("Education", p("B.S. Computer Engineering, Northeastern University, 2020")),
        ]}),
    ("14-typos-frontend", {
        "name": "Sam Ortiz", "contact": "sam.ortiz@example.com · (555) 303-8812 · samortiz.dev · Phoenix, AZ",
        "sections": [
            ("Experience", jobs_html([
                ("Frontend Developer", "Sunbelt Media", "2021 – Present", [
                    "Developped a React component libary used acros 5 aplications.",
                    "Recieved praise for improving acessibility to WCAG AA on the main site.",
                    "Reduced bundle size by 35% with code spliting and lazy loading."])])),
            ("Skills", p("Javscript, TypeScript, React, Next.js, Tailwind, Jest, Playwright")),
            ("Education", p("B.S. Computer Science, Arizona State Univeristy, 2021")),
        ]}),
    ("15-dense-paragraphs", {
        "name": "Nina Patel", "contact": "nina.patel@example.com · (555) 618-4470 · Columbus, OH",
        "sections": [
            ("Experience",
             "<p><b>Software Engineer, Brightpath Logistics, 2021 – Present.</b> I worked on the shipment tracking "
             "platform where I built new React pages for the dispatch team and also wrote Python services that "
             "ingest carrier updates, and later I moved our deploys to GitHub Actions which made releases faster, "
             "and I also mentored two interns and helped with code reviews and on-call for the API which handles "
             "about 3 million requests a day, while also working with product on the roadmap.</p>"
             "<p><b>Junior Developer, Rivergate Bank, 2019 – 2021.</b> Built internal reporting tools in Python and "
             "SQL for the risk team and maintained a legacy Java service and wrote tests for it and also "
             "documented the deployment process which had never been written down before.</p>"),
            ("Skills", p("React, TypeScript, Python, SQL, Java, GitHub Actions, PostgreSQL")),
            ("Education", p("B.S. Computer Science, Ohio State University, 2019")),
        ]}),
    ("16-no-contact", {
        "name": "Leo Novak", "contact": "Software Engineer",
        "sections": [
            ("Experience", jobs_html([
                ("Software Engineer", "Ironleaf Games", "2022 – Present", [
                    "Built a React and TypeScript admin dashboard used by 30 support staff.",
                    "Wrote Python services for player analytics handling 50k events per minute.",
                    "Added end-to-end tests with Playwright, cutting release bugs by 40%."])])),
            ("Skills", p("TypeScript, React, Python, FastAPI, PostgreSQL, Playwright")),
            ("Education", p("B.S. Computer Science, University of Michigan, 2022")),
        ]}),
    ("17-generic-objective", {
        "name": "Ava Thompson", "contact": "ava.thompson@example.com · (555) 524-1189 · Portland, ME",
        "sections": [
            ("Objective", p("Hardworking, passionate, detail-oriented team player seeking a challenging role in a "
                            "dynamic company where I can leverage my synergistic skills and grow.")),
            ("Experience", jobs_html([
                ("Software Engineer", "Coastline Apps", "2021 – Present", [
                    "Built a React Native booking app with 25k monthly users.",
                    "Designed the Python and FastAPI backend and its PostgreSQL schema.",
                    "Cut crash rate from 2.1% to 0.4% by adding error monitoring and tests."])])),
            ("Skills", p("TypeScript, React, React Native, Python, FastAPI, PostgreSQL")),
            ("Education", p("B.S. Computer Science, University of Maine, 2021")),
        ]}),
]

STRONG_ABSENT = ["missing_metrics", "spelling", "missing_contact"]

# id, resume file, job, expected score ranges, planted problems, problems that should NOT be flagged
CASES = [
    ("strong-newgrad-fullstack", "01-strong-new-grad-swe", "fullstack", {"overallScore": (70, 100)}, [], STRONG_ABSENT),
    ("strong-newgrad-vs-design", "01-strong-new-grad-swe", "design", {"overallScore": (0, 55), "skills": (0, 55)}, [], []),
    ("midlevel-backend-go", "02-midlevel-backend-2-pages", "backend_go", {"overallScore": (75, 100)}, [], STRONG_ABSENT),
    ("midlevel-backend-no-job", "02-midlevel-backend-2-pages", "none", {"overallScore": (70, 100)}, [], STRONG_ABSENT),
    ("weak-vague-fullstack", "03-weak-vague-swe", "fullstack", {"overallScore": (0, 50)},
     ["vague_bullets", "missing_metrics", "generic_summary", "spelling"], []),
    ("data-analyst-data", "04-data-analyst", "data", {"overallScore": (65, 100)}, [], ["missing_metrics"]),
    ("data-analyst-vs-go", "04-data-analyst", "backend_go", {"overallScore": (0, 50), "skills": (0, 50)}, ["missing_skill"], []),
    ("designer-design", "05-product-designer", "design", {"overallScore": (65, 100)}, [], ["missing_metrics"]),
    ("designer-vs-frontend", "05-product-designer", "frontend", {"overallScore": (0, 60)}, [], []),
    ("two-column-frontend", "06-frontend-two-column", "frontend", {"overallScore": (70, 100)}, [], STRONG_ABSENT),
    ("teacher-fullstack", "07-teacher-to-bootcamp-dev", "fullstack", {"overallScore": (40, 80)}, [], []),
    ("sparse-intern-fullstack", "08-sparse-intern", "fullstack", {"overallScore": (0, 45)},
     ["missing_metrics", "vague_bullets"], []),
    ("senior-fullstack", "09-senior-fullstack-long", "fullstack", {"overallScore": (75, 100)}, [], STRONG_ABSENT),
    ("devops-devops", "10-devops-table-skills", "devops", {"overallScore": (75, 100)}, [], STRONG_ABSENT),
    ("devops-vs-data", "10-devops-table-skills", "data", {"overallScore": (0, 50), "skills": (0, 50)}, [], []),
    ("scanned-fullstack", "11-scanned-image-only", "fullstack", {"overallScore": (65, 100)}, [], ["missing_metrics"]),
    ("planted-no-metrics", "12-no-metrics-swe", "fullstack", {"overallScore": (35, 80)}, ["missing_metrics"], []),
    ("planted-missing-go", "13-python-backend-no-go", "backend_go", {"overallScore": (20, 70)}, ["missing_skill"], []),
    ("planted-typos", "14-typos-frontend", "frontend", {"overallScore": (30, 80)}, ["spelling"], []),
    ("planted-dense", "15-dense-paragraphs", "fullstack", {"overallScore": (30, 75)}, ["formatting"], []),
    ("planted-no-contact", "16-no-contact", "fullstack", {"overallScore": (30, 85)}, ["missing_contact"], []),
    ("planted-generic-objective", "17-generic-objective", "fullstack", {"overallScore": (40, 90)}, ["generic_summary"], []),
]


def resume_path(name: str) -> Path:
    return (PLANTED if name in dict(PLANTED_RESUMES) else SAMPLES) / f"{name}.pdf"


def flagged(feedback: dict, issue: str) -> bool:
    """True if any "improve" tip mentions the issue."""
    pattern = re.compile(ISSUES[issue], re.IGNORECASE)
    for key, section in feedback.items():
        if not isinstance(section, dict):
            continue  # overallScore
        for tip in section.get("tips", []):
            if tip.get("type") == "improve" and pattern.search(f'{tip.get("tip", "")}. {tip.get("explanation", "")}'):
                return True
    return False


def build() -> None:
    if not (SAMPLES / "01-strong-new-grad-swe.pdf").exists():
        samples.main()
    PLANTED.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        for name, data in PLANTED_RESUMES:
            page = Path(tmp) / f"{name}.html"
            page.write_text(f"<!doctype html><meta charset='utf-8'><style>{CSS}</style>{single_column(data)}")
            samples.chrome(f"--print-to-pdf={PLANTED / (name + '.pdf')}", page.as_uri())
            print("wrote", name + ".pdf")


if __name__ == "__main__":
    build()
