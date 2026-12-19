import { useState } from 'react'
import { useNavigate } from 'react-router'

const W = 320, H = 132
const PAD = { top: 14, right: 30, bottom: 22, left: 26 }
const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric' })

/** Overall score across versions of one resume (reviews for the same job, oldest first). */
const ScoreChart = ({ title, reviews }: { title: string; reviews: Resume[] }) => {
    const navigate = useNavigate()
    const [active, setActive] = useState<number | null>(null)

    const plotW = W - PAD.left - PAD.right, plotH = H - PAD.top - PAD.bottom
    // evenly spaced by version: the order matters more than the gap between dates
    const x = (i: number) => PAD.left + (reviews.length === 1 ? plotW / 2 : (i / (reviews.length - 1)) * plotW)
    const y = (score: number) => PAD.top + (1 - score / 100) * plotH
    const scores = reviews.map((r) => r.feedback.overallScore)
    const points = scores.map((s, i) => `${x(i)},${y(s)}`).join(' ')
    const date = (r: Resume) => (r.createdAt ? dateFormat.format(r.createdAt) : 'Undated')
    const change = scores[scores.length - 1] - scores[0]

    // the crosshair snaps to the nearest version, so readers aim at a column, not a 2px line
    const onPointerMove = (e: React.PointerEvent<SVGSVGElement>) => {
        const box = e.currentTarget.getBoundingClientRect()
        const px = ((e.clientX - box.left) / box.width) * W
        let nearest = 0
        scores.forEach((_, i) => { if (Math.abs(x(i) - px) < Math.abs(x(nearest) - px)) nearest = i })
        setActive(nearest)
    }

    const shown = active === null ? null : reviews[active]

    return (
        <figure className="panel p-4">
            <figcaption className="flex items-baseline justify-between gap-3">
                <span className="truncate text-sm font-medium">{title}</span>
                <span className="shrink-0 text-xs text-muted">
                    {reviews.length} versions · <span className="num">{change > 0 ? `+${change}` : change}</span> since first
                </span>
            </figcaption>

            <div className="relative mt-2">
                <svg viewBox={`0 0 ${W} ${H}`} className="w-full overflow-visible" role="img"
                     aria-label={`${title}: overall score from ${scores[0]} to ${scores[scores.length - 1]} across ${reviews.length} versions`}
                     onPointerMove={onPointerMove} onPointerLeave={() => setActive(null)}>
                    {[0, 50, 100].map((t) => (
                        <g key={t}>
                            <line x1={PAD.left} x2={W - PAD.right} y1={y(t)} y2={y(t)} className="stroke-line" strokeWidth={1}/>
                            <text x={PAD.left - 6} y={y(t)} dy="0.32em" textAnchor="end" className="fill-subtle text-[9px] num">{t}</text>
                        </g>
                    ))}
                    <text x={x(0)} y={H - 4} textAnchor="start" className="fill-subtle text-[9px]">{date(reviews[0])}</text>
                    <text x={x(reviews.length - 1)} y={H - 4} textAnchor="end" className="fill-subtle text-[9px]">{date(reviews[reviews.length - 1])}</text>

                    {active !== null && (
                        <line x1={x(active)} x2={x(active)} y1={PAD.top} y2={H - PAD.bottom} className="stroke-line-strong" strokeWidth={1}/>
                    )}
                    {active !== null && (
                        // halo on the active point; also the keyboard focus indicator (outlines are unreliable on SVG)
                        <circle cx={x(active)} cy={y(scores[active])} r={9} fill="none" className="stroke-accent" strokeWidth={1.5} opacity={0.6}/>
                    )}
                    <polyline points={points} fill="none" className="stroke-accent" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"/>

                    {reviews.map((r, i) => (
                        <circle key={r.id} cx={x(i)} cy={y(scores[i])} r={4}
                                className="cursor-pointer fill-accent stroke-raised outline-none" strokeWidth={2}
                                tabIndex={0} role="link" aria-label={`${date(r)}: ${scores[i]}. Open this review`}
                                onFocus={() => setActive(i)} onBlur={() => setActive(null)}
                                onClick={() => navigate(`/resume/${r.id}`)}
                                onKeyDown={(e) => { if (e.key === 'Enter') navigate(`/resume/${r.id}`) }}/>
                    ))}
                    {/* value at the end of the line */}
                    <text x={x(reviews.length - 1) + 9} y={y(scores[scores.length - 1])} dy="0.32em" className="fill-fg text-[10px] font-medium num">
                        {scores[scores.length - 1]}
                    </text>
                </svg>

                {shown && (
                    <div className="pointer-events-none absolute -translate-x-1/2 -translate-y-full rounded-md border border-line-strong bg-bg px-2 py-1 text-xs shadow-lg"
                         style={{ left: `${(x(active!) / W) * 100}%`, top: `${(y(scores[active!]) / H) * 100}%`, marginTop: -10 }}>
                        <span className="text-muted">{date(shown)}</span> <span className="font-medium num">{scores[active!]}</span>
                    </div>
                )}
            </div>

            {/* table view for screen readers */}
            <ol className="sr-only">
                {reviews.map((r, i) => <li key={r.id}>{date(r)}: {scores[i]}</li>)}
            </ol>
        </figure>
    )
}

export default ScoreChart
