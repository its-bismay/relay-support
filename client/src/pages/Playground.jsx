import { useEffect, useRef, useState } from "react"
import { ArrowCounterClockwise, ArrowRight, Brain, ChatCenteredText, CheckCircle, Copy, Database, GitBranch, Info, PaperPlaneTilt, Sparkle, SpinnerGap, UserCircle, WarningCircle } from "@phosphor-icons/react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Textarea } from "@/components/ui/textarea"
import { Skeleton } from "@/components/ui/skeleton"
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
import { runAgent } from "@/lib/api"
import { conversationContext, conversationBytes } from "@/lib/conversation"

const examples = [
  "How do I return an item?",
  "I was charged twice for my order.",
  "¿Cómo puedo rastrear mi pedido?",
]
const pretty = (text) => String(text ?? "").replaceAll("_", " ").replace(/^./, c => c.toUpperCase())

function SectionTitle({ icon: Icon, children, detail }) {
  return <div className="flex min-w-0 items-center gap-3">
    <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-primary/15 text-chart-5"><Icon size={20} weight="duotone" /></span>
    <div className="min-w-0"><h2 className="font-heading text-base font-semibold leading-tight">{children}</h2>{detail && <p className="mt-0.5 text-xs text-muted-foreground">{detail}</p>}</div>
  </div>
}

function DatasetIntroduction() {
  return <section className="workspace-dataset">
    <div>
      <h1 className="font-heading text-3xl font-medium tracking-tight sm:text-4xl">Agent playground</h1>
      <p className="mt-3 max-w-xl text-sm leading-relaxed text-muted-foreground">Test the agent against a multilingual subset of Customer Support on Twitter. Retrieved AmazonHelp conversations are from 2017 and serve as historical examples, not current customer service policy.</p>
      <a href="https://www.kaggle.com/datasets/thoughtvector/customer-support-on-twitter" target="_blank" rel="noreferrer" className="mt-3 inline-flex items-center gap-1.5 text-sm font-semibold text-chart-5 hover:underline">View original dataset <ArrowRight size={15} /></a>
    </div>
    <dl className="workspace-dataset-stats">
      {[["1,000", "Historical threads"], ["4,281", "Messages"], ["1,753", "Indexed support pairs"], ["50", "Held-out cases"]].map(([value, label]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
    </dl>
  </section>
}

async function copyText(text, label) {
  try {
    await navigator.clipboard.writeText(text)
    toast.success(`${label} copied`)
  } catch {
    toast.error("Could not copy. Select and copy the text manually.")
  }
}

// Render JSON as text tokens, never HTML, using only the existing theme palette.
function JsonCode({ value }) {
  const json = JSON.stringify(value, null, 2)
  const tokens = json.split(/("(?:\\.|[^"\\])*"\s*:|"(?:\\.|[^"\\])*"|-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|\b(?:true|false|null)\b)/g)
  return <pre className="workspace-json" tabIndex={0} aria-label="Jev JSON response"><code>{tokens.map((token, i) => {
    const type = token.startsWith('"') ? (token.trimEnd().endsWith(":") ? "key" : "string") : /^(true|false|null)$/.test(token) ? "literal" : /^-?\d/.test(token) ? "number" : "punctuation"
    return <span key={i} className={`json-${type}`}>{token}</span>
  })}</code></pre>
}

function ResultCard({ icon, title, detail, action, children }) {
  return <Card className="workspace-result-card">
    <div className="workspace-result-header"><SectionTitle icon={icon} detail={detail}>{title}</SectionTitle>{action}</div>
    <div className="workspace-result-content">{children}</div>
  </Card>
}

function JevPanel({ jev }) {
  return <ResultCard icon={Brain} title="Jev classification" detail="Structured output" action={jev && <Button variant="ghost" size="icon-sm" aria-label="Copy Jev JSON" onClick={() => copyText(JSON.stringify(jev, null, 2), "JSON")}><Copy /></Button>}>
    {jev ? <>
      <div className="workspace-jev-summary">{[["Intent", pretty(jev.intent)], ["Urgency", pretty(jev.urgency)], ["Initial route", pretty(jev.action)]].map(([label, value]) => <div key={label}><p>{label}</p><strong>{value}</strong></div>)}</div>
      <JsonCode value={jev} />
    </> : <p className="workspace-unavailable">No classification was returned.</p>}
  </ResultCard>
}

function RetrievalPanel({ hits }) {
  return <ResultCard icon={Database} title="Top-K retrieval" detail={`${hits.length} of 5 historical examples`}>
    {hits.length ? <>
      <p className="text-xs leading-relaxed text-muted-foreground">Ranked by cosine similarity. Expand a match to inspect its historical reply and context.</p>
      <Accordion defaultValue={[]} multiple className="workspace-retrieval-list">
        {hits.map(hit => <AccordionItem key={hit.source_id} value={hit.source_id}>
          <AccordionTrigger className="items-start gap-2 p-3 hover:no-underline">
            <div className="min-w-0 flex-1">
              <div className="mb-2 flex flex-wrap items-center gap-1.5 text-xs"><span className="workspace-rank">{String(hit.rank).padStart(2, "0")}</span><span className="font-heading font-semibold text-chart-5 tabular-nums">{hit.cosine_similarity.toFixed(3)} similarity</span>{hit.used_in_draft && <Badge variant="outline">Cited</Badge>}</div>
              <p className="line-clamp-3 text-sm font-semibold [overflow-wrap:anywhere]">{hit.customer_text}</p>
              <p className="mt-1.5 text-xs font-normal text-muted-foreground">{hit.brand} · {hit.customer_language.toUpperCase()} → {hit.reply_language.toUpperCase()}</p>
            </div>
          </AccordionTrigger>
          <AccordionContent className="workspace-retrieval-detail">
            <div className="rounded-lg bg-muted p-3"><strong>Historical reply</strong><p className="mt-1 whitespace-pre-wrap [overflow-wrap:anywhere]">{hit.historical_reply}</p></div>
            <div><strong>Conversation context</strong><p className="mt-1 whitespace-pre-wrap text-muted-foreground [overflow-wrap:anywhere]">{hit.excerpt}</p></div>
            <div className="flex flex-wrap gap-1.5"><Badge variant="outline">Source {hit.source_id}</Badge><Badge variant="outline">Thread {hit.conversation_id}</Badge>{hit.context_truncated && <Badge variant="outline">Context truncated</Badge>}{hit.attachment_or_link && <Badge variant="outline">Attachment / link</Badge>}</div>
          </AccordionContent>
        </AccordionItem>)}
      </Accordion>
    </> : <p className="workspace-unavailable">No historical examples were retrieved.</p>}
  </ResultCard>
}

function DecisionPanel({ result }) {
  const { decision, draft, error } = result
  const escalated = decision.requires_human_review
  return <ResultCard icon={GitBranch} title="Decision & reply" detail="Final agent output">
    {error && <div role="alert" className="workspace-error"><WarningCircle size={20} weight="fill" className="shrink-0 text-destructive" /><div><strong>{pretty(error.stage)} failed</strong><p>{error.message}</p></div></div>}
    <div className={`workspace-decision ${escalated ? "needs-review" : "normal-guidance"}`}>
      {escalated ? <UserCircle size={25} weight="duotone" className="shrink-0" /> : <CheckCircle size={25} weight="duotone" className="shrink-0 text-chart-5" />}
      <div><strong className="font-heading text-base">{escalated ? "Human review required" : "Normal guidance"}</strong><p className="mt-1 text-xs text-muted-foreground">{escalated ? "Escalation recommended. No ticket created." : "Safe draft or clarification."}</p></div>
    </div>
    <ul className="space-y-2 text-sm text-muted-foreground">{decision.reasons.map((reason, i) => <li key={i} className="flex items-start gap-2"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-chart-3" />{reason}</li>)}</ul>
    <div className="space-y-3 border-t pt-4">
      <div className="flex items-center justify-between gap-2"><h3 className="flex items-center gap-2 font-heading font-semibold"><Sparkle size={18} className="text-chart-5" /> Drafted reply</h3>{draft && <Button variant="ghost" size="sm" onClick={() => copyText(draft.reply, "Draft")}><Copy /> Copy</Button>}</div>
      {draft ? <>
        <p className="workspace-draft">{draft.reply}</p>
        <div className="flex flex-wrap gap-1.5"><Badge variant="outline">{pretty(draft.kind)}</Badge>{draft.source_ids.map(id => <Badge key={id} variant="outline">Source {id}</Badge>)}{draft.needs_human_review && <Badge variant="secondary">Gemini requests review</Badge>}</div>
        {draft.review_reason && <p className="text-xs text-muted-foreground">{draft.review_reason}</p>}
        <p className="text-xs text-muted-foreground">AI-generated draft only. No message has been sent.</p>
      </> : <p className="workspace-unavailable">No draft was generated.</p>}
    </div>
  </ResultCard>
}

function LoadingResults() {
  return <div className="workspace-results-grid" role="status" aria-live="polite" aria-label="Workflow running">
    <ResultCard icon={Brain} title="Jev classification" detail="Waiting for output"><div aria-hidden="true" className="space-y-3"><div className="grid grid-cols-3 gap-2">{Array.from({length:3},(_,i)=><Skeleton key={i} className="h-14 rounded-lg" />)}</div><div className="rounded-xl border p-4 space-y-3">{Array.from({length:12},(_,i)=><Skeleton key={i} className="h-3 rounded-sm" style={{width:`${[58,82,45,72,55,90][i%6]}%`}} />)}</div></div></ResultCard>
    <ResultCard icon={Database} title="Top-K retrieval" detail="Waiting for output"><div aria-hidden="true" className="space-y-2">{Array.from({length:5},(_,i)=><div key={i} className="space-y-2 rounded-xl border p-3"><Skeleton className="h-3 w-1/3 rounded-sm" /><Skeleton className="h-3 w-full rounded-sm" /><Skeleton className="h-3 w-2/3 rounded-sm" /></div>)}</div></ResultCard>
    <ResultCard icon={GitBranch} title="Decision & reply" detail="Waiting for output"><div aria-hidden="true" className="space-y-3"><Skeleton className="h-16 rounded-xl" /><Skeleton className="h-3 w-4/5 rounded-sm" /><Skeleton className="h-3 w-2/3 rounded-sm" /><div className="border-t pt-4"><Skeleton className="mb-3 h-4 w-1/2 rounded-sm" /><Skeleton className="h-28 rounded-xl" /></div></div></ResultCard>
  </div>
}

function ChatHistory({ runs, selectedId, onSelect, loading, containerRef }) {
  if (!runs.length) return null
  return <div ref={containerRef} className="workspace-chat-history" aria-label="Conversation history">
    {runs.map((run, i) => <div className="workspace-chat-turn" key={run.id}>
      <button type="button" className="workspace-chat-message" aria-pressed={selectedId === run.id} disabled={loading} onClick={() => onSelect(run.id)}>
        <div className="workspace-chat-label"><span>You · Turn {i + 1}</span><span>{selectedId === run.id ? "Selected" : "Inspect results"}</span></div>
        <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{run.text}</p>
      </button>
      {run.status === "pending" ? <div className="workspace-chat-reply flex items-center gap-2 text-sm text-muted-foreground"><SpinnerGap size={18} className="animate-spin text-chart-5" /> Processing message…</div>
        : run.result?.draft ? <div className="workspace-chat-reply"><div className="workspace-chat-label justify-start"><Sparkle size={15} className="text-chart-5" /> Draft · not sent</div><p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{run.result.draft.reply}</p></div>
        : <div className="workspace-chat-reply text-sm text-muted-foreground">{run.status === "failed" ? "Request failed. Select this turn to retry." : "No draft returned. See workflow results."}</div>}
    </div>)}
  </div>
}

export default function Playground() {
  const [message, setMessage] = useState("")
  const [runs, setRuns] = useState([])
  const [selectedId, setSelectedId] = useState(null)
  const [loading, setLoading] = useState(false)
  const controller = useRef(null)
  const nextId = useRef(0)
  const toastId = useRef(null)
  const textRef = useRef(null)
  const historyRef = useRef(null)
  const resultHeading = useRef(null)

  useEffect(() => () => {
    controller.current?.abort()
    if (toastId.current !== null) toast.dismiss(toastId.current)
  }, [])
  useEffect(() => {
    if (historyRef.current) historyRef.current.scrollTop = historyRef.current.scrollHeight
  }, [runs])
  useEffect(() => {
    if (selectedId !== null) {
      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches
      resultHeading.current?.scrollIntoView({ block: "start", behavior: reducedMotion ? "instant" : "smooth" })
    }
  }, [selectedId])

  const context = conversationContext(runs)
  const selected = runs.find(run => run.id === selectedId)
  const exceedsContext = context.length > 50 || conversationBytes(message, context) > 24000
  const canRun = !!message.trim() && !exceedsContext && !loading && message.length <= 8000

  async function submit(event) {
    event.preventDefault()
    if (!canRun || controller.current) return
    const input = message.trim()
    const id = ++nextId.current
    const current = new AbortController()
    controller.current = current
    setRuns(previous => [...previous, { id, text: input, status: "pending" }])
    setSelectedId(id)
    setLoading(true)
    setMessage("")
    toastId.current = toast.loading("Message submitted", { description: "Waiting for the agent workflow." })
    try {
      const result = await runAgent(input, context, current.signal)
      if (current.signal.aborted) return
      setRuns(previous => previous.map(run => run.id === id ? { ...run, result, status: result.error ? "partial" : "complete" } : run))
      if (result.error) toast.warning("Workflow needs human review", { id: toastId.current, description: result.error.message, duration: 6000 })
      else toast.success("Reply received", { id: toastId.current, description: "Classification, retrieval and final decision are ready.", duration: 4000 })
    } catch (err) {
      if (!current.signal.aborted) {
        setRuns(previous => previous.map(run => run.id === id ? { ...run, status: "failed", error: err.message } : run))
        toast.error("Request failed", { id: toastId.current, description: err.message, duration: 6000 })
      }
    } finally {
      if (!current.signal.aborted) {
        controller.current = null
        toastId.current = null
        setLoading(false)
      }
    }
  }

  function reset() {
    if (loading) return
    setRuns([])
    setSelectedId(null)
    setMessage("")
    textRef.current?.focus()
    toast.info("New conversation started")
  }

  function retryMessage() {
    setMessage(selected.text)
    textRef.current?.focus()
  }

  return <main className="site-width workspace-page min-h-[calc(100vh-130px)]">
    <DatasetIntroduction />
    <Card className="workspace-chat-card">
      <div className="workspace-chat-header"><SectionTitle icon={ChatCenteredText} detail={runs.length ? `${runs.length} customer turn${runs.length === 1 ? "" : "s"} · session only` : "Start with a customer support question"}>Conversation</SectionTitle><Button type="button" variant="outline" size="sm" className="h-9" disabled={loading || (!runs.length && !message)} onClick={reset}><ArrowCounterClockwise /> New conversation</Button></div>
      <ChatHistory runs={runs} selectedId={selectedId} onSelect={setSelectedId} loading={loading} containerRef={historyRef} />
      <form onSubmit={submit} className="workspace-composer">
        <label htmlFor="customer-message" className="sr-only">Customer message</label>
        <Textarea ref={textRef} id="customer-message" placeholder={runs.length ? "Ask a follow-up question…" : "Ask a customer support question…"} rows={3} maxLength={8000} className="workspace-prompt" value={message} onChange={event => setMessage(event.target.value)} disabled={loading} />
        <div className="workspace-composer-actions">
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            {!runs.length && examples.map(example => <Button key={example} type="button" size="sm" variant="outline" className="h-auto whitespace-normal px-2.5 py-1.5 text-left text-xs" disabled={loading} onClick={() => { setMessage(example); textRef.current?.focus() }}>{example}</Button>)}
            {runs.length > 0 && <span className="text-xs text-muted-foreground">{context.length} prior context turns · safe drafts are simulated support replies</span>}
          </div>
          <Button type="submit" disabled={!canRun} className="h-10 rounded-xl px-4 font-semibold">{loading ? <><SpinnerGap className="animate-spin" /> Running…</> : <>Send message <PaperPlaneTilt weight="fill" /></>}</Button>
        </div>
        {exceedsContext && <p role="alert" className="text-xs text-destructive">Conversation limit reached (50 prior turns or 24,000 UTF-8 bytes). Start a new conversation or shorten your message.</p>}
        <p className="flex items-start gap-2 text-xs leading-relaxed text-muted-foreground"><Info size={15} className="mt-0.5 shrink-0" /> Use synthetic messages, not private customer data. Messages are submitted to the AI providers.</p>
      </form>
    </Card>

    {selected && <section aria-label="Agent results" className="workspace-results-section">
      <div ref={resultHeading} className="workspace-results-heading"><div><h2 className="font-heading text-xl font-semibold">Workflow results</h2><p className="mt-1 text-xs text-muted-foreground">Turn {runs.indexOf(selected) + 1} · {selected.status === "pending" ? "Processing request" : "Select a message above to inspect its results"}</p></div>{selected.status === "pending" && <span className="flex shrink-0 items-center gap-2 text-xs font-medium text-chart-5"><SpinnerGap size={17} className="animate-spin" /> Running workflow</span>}</div>
      {selected.status === "pending" ? <LoadingResults /> : selected.result ? <div key={selected.id} className="workspace-results-grid result-enter"><JevPanel jev={selected.result.jev} /><RetrievalPanel hits={selected.result.rag_results} /><DecisionPanel result={selected.result} /></div> : <Card role="alert" className="rounded-2xl border border-destructive/30 p-5 shadow-none ring-0"><div className="flex items-start gap-3"><WarningCircle size={25} weight="duotone" className="shrink-0 text-destructive" /><div><h3 className="font-heading text-lg font-semibold">Unable to run the workflow</h3><p className="mt-1 text-sm text-muted-foreground">{selected.error}</p></div></div><Button variant="outline" disabled={loading} className="w-fit" onClick={retryMessage}>Restore message <ArrowCounterClockwise /></Button></Card>}
    </section>}
  </main>
}
