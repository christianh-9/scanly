// node --test app/lib/history.test.ts
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { groupByJob, scoreChanges } from './history.ts'

const review = (id: string, jobTitle: string | undefined, score: number, createdAt: number) =>
    ({ id, jobTitle, createdAt, feedback: { overallScore: score } }) as Resume

const reviews = [
    review('c', 'Frontend Engineer', 78, 3),
    review('a', 'frontend engineer ', 62, 1),  // same job, different case and spacing
    review('x', 'Data Analyst', 55, 2),
    review('g', undefined, 70, 4),
    review('b', 'Frontend Engineer', 70, 2),
]

test('groups by job title, ignoring case and spacing, oldest first', () => {
    const groups = groupByJob(reviews)
    assert.deepEqual(groups.get('frontend engineer')!.map((r) => r.id), ['a', 'b', 'c'])
    assert.deepEqual(groups.get('general review')!.map((r) => r.id), ['g'])
})

test('score change is against the previous review for the same job only', () => {
    const changes = scoreChanges(reviews)
    assert.equal(changes.get('b'), 8)   // 70 - 62
    assert.equal(changes.get('c'), 8)   // 78 - 70
    assert.equal(changes.has('a'), false)  // first version
    assert.equal(changes.has('x'), false)  // other job, never compared with Frontend
})
