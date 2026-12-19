// Reviews for the same job title count as versions of one resume, since that's what re-scanning looks like.
// Scores are measured against the job, so comparing across job titles would be misleading.

export const GENERAL = 'General review'

// How far the same resume's score moves between runs, from eval/results/2026-12-18-1203-baseline.json:
// overall moved <= 5 in 19 of 21 cases; a category moved <= 10 in 20 of 21. Smaller changes may be noise.
export const NOISE = { overall: 5, category: 10 }

export const jobKey = (resume: Pick<Resume, 'jobTitle'>): string =>
    resume.jobTitle?.trim().toLowerCase() || GENERAL.toLowerCase()

/** Reviews grouped by job title, each group oldest first. */
export function groupByJob(resumes: Resume[]): Map<string, Resume[]> {
    const groups = new Map<string, Resume[]>()
    for (const resume of [...resumes].sort((a, b) => (a.createdAt ?? 0) - (b.createdAt ?? 0))) {
        const key = jobKey(resume)
        groups.set(key, [...(groups.get(key) ?? []), resume])
    }
    return groups
}

/** Overall score change since the previous review for the same job, or undefined if this is the first. */
export function scoreChanges(resumes: Resume[]): Map<string, number> {
    const changes = new Map<string, number>()
    for (const group of groupByJob(resumes).values()) {
        group.forEach((resume, i) => {
            if (i > 0) changes.set(resume.id, resume.feedback.overallScore - group[i - 1].feedback.overallScore)
        })
    }
    return changes
}
