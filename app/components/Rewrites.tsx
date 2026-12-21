import { useState } from "react";

// [X%] and [N users] are blanks for the person to fill in with their real numbers
const withBlanks = (text: string) =>
  text.split(/(\[[^\]]+\])/).map((part, i) =>
    part.startsWith("[")
      ? <mark key={i} className="rounded bg-warn/15 px-1 text-warn">{part}</mark>
      : part);

const Rewrites = ({ rewrites }: { rewrites: Rewrite[] }) => {
  const [copied, setCopied] = useState<number | null>(null);

  const copy = async (text: string, i: number) => {
    await navigator.clipboard.writeText(text);
    setCopied(i);
    setTimeout(() => setCopied((c) => (c === i ? null : c)), 1500);
  };

  return (
    <section aria-labelledby="rewrites" className="panel">
      <div className="border-b border-line px-5 py-4">
        <h2 id="rewrites" className="font-semibold">Suggested rewrites</h2>
        <p className="mt-0.5 text-sm text-muted">
          Your vaguest bullets, rewritten. Fill in the <mark className="rounded bg-warn/15 px-1 text-warn">[blanks]</mark> with your real numbers, and check each one says only what you actually did.
        </p>
      </div>
      <ol className="divide-y divide-line">
        {rewrites.map((r, i) => (
          <li key={i} className="grid gap-2 px-5 py-4 text-sm">
            <p className="text-muted line-through decoration-line-strong">
              <span className="sr-only">Before: </span>{r.original}
            </p>
            <div className="flex items-start justify-between gap-3">
              <p className="text-fg"><span className="sr-only">After: </span>{withBlanks(r.rewrite)}</p>
              <button className="btn-secondary shrink-0 px-2.5 py-1 text-xs" onClick={() => copy(r.rewrite, i)}
                      aria-label={`Copy rewrite ${i + 1}`}>
                {copied === i ? "Copied" : "Copy"}
              </button>
            </div>
            <p className="text-xs text-subtle">{r.why}</p>
          </li>
        ))}
      </ol>
      <p className="sr-only" aria-live="polite">{copied !== null ? "Copied" : ""}</p>
    </section>
  );
};

export default Rewrites;
