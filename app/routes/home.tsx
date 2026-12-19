import type { Route } from "./+types/home";
import NavBar from "~/components/NavBar";
import ResumeCard from "~/components/ResumeCard";
import ScoreChart from "~/components/ScoreChart";
import { GENERAL, groupByJob, scoreChanges } from "~/lib/history";
import Landing from "~/components/Landing";
import { UploadIcon } from "~/components/Icons";
import { useEffect, useMemo, useState } from "react";
import { usePuterStore } from "~/lib/puter";
import { Link, useNavigate } from "react-router";

export function meta({}: Route.MetaArgs) {
  return [
    { title: "Scanly" },
    { name: "description", content: "Blunt, specific feedback on your resume." },
  ];
}

export default function Home() {
    const { auth, isLoading, kv } = usePuterStore();
    const [resumes, setResumes] = useState<Resume[]>([])
    const [loadingResumes, setLoadingResumes] = useState(true)
    const [selecting, setSelecting] = useState(false)
    const [selected, setSelected] = useState<string[]>([])
    const navigate = useNavigate()

    const changes = useMemo(() => scoreChanges(resumes), [resumes])
    // a chart only for jobs with more than one version
    const progress = useMemo(() => [...groupByJob(resumes).values()].filter((g) => g.length > 1), [resumes])

    useEffect(() => {
      if(!auth.isAuthenticated) return
      const loadResumes = async () => {
        setLoadingResumes(true)

        const resumes = (await kv.list('resume:*', true)) as KVItem[];

        // old versions saved reviews before the analysis finished
        const parsedResumes = resumes
            ?.map((resume) => JSON.parse(resume.value) as Resume)
            .filter((resume) => typeof resume.feedback === 'object')
            .sort((a, b) => (b.createdAt ?? 0) - (a.createdAt ?? 0))

        setResumes(parsedResumes || [])
        setLoadingResumes(false)
      }
      loadResumes()
    }, [auth.isAuthenticated])

  const removeResume = (id: string) => {
    setResumes((all) => all.filter((r) => r.id !== id))
    setSelected((ids) => ids.filter((x) => x !== id))
  }

  // keeps the two most recent picks
  const toggleSelected = (id: string) =>
    setSelected((ids) => ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id].slice(-2))

  const compare = () => {
    // older review on the left
    const [a, b] = selected.map((id) => resumes.find((r) => r.id === id)!).sort((x, y) => (x.createdAt ?? 0) - (y.createdAt ?? 0))
    navigate(`/compare?a=${a.id}&b=${b.id}`)
  }

  if (!isLoading && !auth.isAuthenticated) {
    return <main className="min-h-screen"><NavBar/><Landing/></main>
  }

  return <main className="min-h-screen">
    <NavBar/>

    <section className="container-page py-10 sm:py-14">
      <div className="mb-6 flex items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">Reviews</h1>
          <p className="mt-1 text-sm text-muted">
            {loadingResumes ? "Loading your reviews…"
              : resumes.length === 0 ? "Nothing reviewed yet."
              : `${resumes.length} ${resumes.length === 1 ? "resume" : "resumes"} reviewed`}
          </p>
        </div>
        {resumes.length > 1 && (
          <div className="flex items-center gap-2">
            {selecting && (
              <button className="btn-primary" disabled={selected.length !== 2} onClick={compare}>
                {selected.length === 2 ? "Compare" : `Select ${2 - selected.length} more`}
              </button>
            )}
            <button className="btn-secondary" aria-pressed={selecting}
                    onClick={() => { setSelecting((on) => !on); setSelected([]) }}>
              {selecting ? "Cancel" : "Compare two"}
            </button>
          </div>
        )}
      </div>

      {!loadingResumes && progress.length > 0 && (
        <section aria-labelledby="progress" className="mb-8">
          <h2 id="progress" className="mb-3 text-sm font-medium text-muted">Progress by job</h2>
          <div className="grid gap-4 md:grid-cols-2">
            {progress.map((group) => (
              <ScoreChart key={group[0].id} title={group[0].jobTitle?.trim() || GENERAL} reviews={group}/>
            ))}
          </div>
        </section>
      )}

      {loadingResumes && (
        <ul className="panel divide-y divide-line overflow-hidden" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <li key={i} className="flex items-center gap-4 px-4 py-3">
              <div className="h-[72px] w-14 animate-pulse rounded bg-hover" />
              <div className="flex-1 space-y-2">
                <div className="h-4 w-40 animate-pulse rounded bg-hover" />
                <div className="h-3 w-24 animate-pulse rounded bg-hover" />
              </div>
            </li>
          ))}
        </ul>
      )}

      {!loadingResumes && resumes.length > 0 && (
        <ul className="panel divide-y divide-line overflow-hidden">
          {resumes.map((resume) => (
            <ResumeCard key={resume.id} resume={resume} onDeleted={() => removeResume(resume.id)}
                        change={changes.get(resume.id)} selecting={selecting}
                        selected={selected.includes(resume.id)} onSelect={() => toggleSelected(resume.id)} />
          ))}
        </ul>
      )}

      {!loadingResumes && resumes.length === 0 && (
        <div className="flex flex-col items-center gap-4 rounded-lg border border-dashed border-line-strong px-6 py-16 text-center">
          <div className="flex size-10 items-center justify-center rounded-full border border-line text-muted">
            <UploadIcon />
          </div>
          <div>
            <h2 className="font-medium">Upload your first resume</h2>
            <p className="mt-1 max-w-sm text-sm text-muted">
              Add the job you're applying for and Scanly scores your resume against it, without sugarcoating.
            </p>
          </div>
          <Link to="/upload" className="btn-primary">Start a review</Link>
        </div>
      )}
    </section>
  </main>
}
