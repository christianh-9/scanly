import { useEffect, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import NavBar from '~/components/NavBar'
import { CATEGORIES } from '~/components/Summary'
import { jobKey, NOISE } from '~/lib/history'
import { usePuterStore } from '~/lib/puter'
import { cn, scoreTone, toneText } from '~/lib/utils'

export const meta = () => ([
    { title: 'Scanly | Compare reviews' },
    { name: 'description', content: 'Two resume reviews side by side' },
])

const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
const ROWS = [{ key: 'overallScore', label: 'Overall' }, ...CATEGORIES] as const

const score = (r: Resume, key: (typeof ROWS)[number]['key']) =>
    key === 'overallScore' ? r.feedback.overallScore : r.feedback[key].score

const Compare = () => {
    const { auth, isLoading, fs, kv } = usePuterStore()
    const [params] = useSearchParams()
    const ids = [params.get('a'), params.get('b')]
    const [reviews, setReviews] = useState<Resume[] | null>(null)
    const [images, setImages] = useState<string[]>([])
    const [notFound, setNotFound] = useState(false)
    const navigate = useNavigate()

    useEffect(() => {
        if (!isLoading && !auth.isAuthenticated) navigate(`/auth?next=/compare?${params}`)
    }, [isLoading, auth.isAuthenticated])

    useEffect(() => {
        if (!auth.isAuthenticated) return
        const urls: string[] = []
        const load = async () => {
            const loaded = await Promise.all(ids.map(async (id) => {
                const raw = id ? await kv.get(`resume:${id}`) : null
                const data: Resume | null = raw ? JSON.parse(raw) : null
                return typeof data?.feedback === 'object' ? data : null
            }))
            if (loaded.some((r) => !r)) return setNotFound(true)
            setReviews(loaded as Resume[])
            const blobs = await Promise.all(loaded.map((r) => fs.read(r!.imagePath)))
            setImages(blobs.map((b) => {
                if (!b) return ''
                const url = URL.createObjectURL(b)
                urls.push(url)
                return url
            }))
        }
        load()
        return () => urls.forEach(URL.revokeObjectURL)
    }, [params.toString(), auth.isAuthenticated])

    if (notFound) {
        return (
            <main className="min-h-screen"><NavBar/>
                <div className="container-page py-16 text-center">
                    <h2 className="font-semibold">Couldn't find both reviews</h2>
                    <p className="mt-1 text-sm text-muted">One of them was deleted. Pick two reviews to compare from your list.</p>
                    <Link to="/" className="btn-primary mt-6">Back to reviews</Link>
                </div>
            </main>
        )
    }

    const [a, b] = reviews ?? []
    const differentJobs = a && b && jobKey(a) !== jobKey(b)

    return (
        <main className="min-h-screen">
            <NavBar/>
            <section className="container-page py-10 sm:py-14">
                <Link to="/" className="text-sm text-muted hover:text-fg">← Back to reviews</Link>
                <h1 className="mt-3 text-2xl font-semibold tracking-tight sm:text-3xl">Compare reviews</h1>

                {!reviews ? (
                    <p className="mt-6 text-sm text-muted">Loading…</p>
                ) : (
                    <>
                        <div className="panel mt-6 overflow-x-auto">
                            <table className="w-full text-sm">
                                <thead>
                                    <tr className="border-b border-line text-left">
                                        <th scope="col" className="px-4 py-3 font-medium text-muted">Category</th>
                                        {[a, b].map((r, i) => (
                                            <th key={r.id} scope="col" className="px-4 py-3 text-right font-medium">
                                                <Link to={`/resume/${r.id}`} className="hover:underline">{i === 0 ? 'Before' : 'After'}</Link>
                                                <span className="block truncate text-xs font-normal text-muted">
                                                    {r.jobTitle || 'General review'}{r.createdAt ? ` · ${dateFormat.format(r.createdAt)}` : ''}
                                                </span>
                                            </th>
                                        ))}
                                        <th scope="col" className="px-4 py-3 text-right font-medium text-muted">Change</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y divide-line">
                                    {ROWS.map(({ key, label }) => {
                                        const before = score(a, key), after = score(b, key), change = after - before
                                        const noise = key === 'overallScore' ? NOISE.overall : NOISE.category
                                        return (
                                            <tr key={key} className={key === 'overallScore' ? 'font-medium' : ''}>
                                                <th scope="row" className="px-4 py-2.5 text-left font-[inherit]">{label}</th>
                                                <td className={cn('px-4 py-2.5 text-right num', toneText[scoreTone(before)])}>{before}</td>
                                                <td className={cn('px-4 py-2.5 text-right num', toneText[scoreTone(after)])}>{after}</td>
                                                <td className={cn('px-4 py-2.5 text-right num',
                                                    Math.abs(change) <= noise ? 'text-subtle' : change > 0 ? 'text-pass' : 'text-fail')}>
                                                    {change > 0 ? `▲ +${change}` : change < 0 ? `▼ −${-change}` : '±0'}
                                                </td>
                                            </tr>
                                        )
                                    })}
                                </tbody>
                            </table>
                        </div>

                        <p className="mt-3 text-xs text-subtle">
                            Grayed-out changes may be noise: the same resume can score up to {NOISE.overall} points apart overall,
                            and {NOISE.category} in a category, between runs.
                            {differentJobs && ' These reviews are for different jobs, so the scores measure fit for different roles.'}
                        </p>

                        <div className="mt-8 grid gap-4 sm:grid-cols-2">
                            {[a, b].map((r, i) => (
                                <figure key={r.id} className="panel overflow-hidden">
                                    <figcaption className="border-b border-line px-4 py-2.5 text-sm font-medium">
                                        {i === 0 ? 'Before' : 'After'}
                                        <span className="font-normal text-muted"> · {r.companyName || 'Untitled review'}</span>
                                    </figcaption>
                                    {images[i]
                                        ? <img src={images[i]} alt={`${i === 0 ? 'Before' : 'After'} resume, first page`} className="w-full bg-white"/>
                                        : <div className="aspect-[8.5/11] animate-pulse bg-hover"/>}
                                </figure>
                            ))}
                        </div>
                    </>
                )}
            </section>
        </main>
    )
}

export default Compare
