import { useEffect, useRef, useState } from "react"
import { ArrowRight, ArrowCounterClockwise, Brain, ChatCenteredText, CheckCircle, Copy, Database, GitBranch, Info, Plus, Sparkle, SpinnerGap, Trash, UserCircle, WarningCircle } from "@phosphor-icons/react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import { Textarea } from "@/components/ui/textarea"
import { Skeleton } from "@/components/ui/skeleton"
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
import { Tabs, TabsList, TabsTrigger, TabsContent } from "@/components/ui/tabs"
import { runAgent } from "@/lib/api"

const examples = [
  "How do I return an item?",
  "I was charged twice for my order.",
  "¿Cómo puedo rastrear mi pedido?",
]
const pretty = (text) => String(text ?? "").replaceAll("_", " ").replace(/^./, c => c.toUpperCase())
const percent = (number) => `${(number * 100).toFixed(1)}%`

function SectionTitle({ icon: Icon, children, detail }) {
  return <div className="flex items-center gap-3"><span className="grid size-9 shrink-0 place-items-center rounded-xl bg-primary/15 text-chart-5"><Icon size={20} weight="duotone" /></span><div><h2 className="font-heading text-lg font-semibold leading-tight">{children}</h2>{detail && <p className="mt-0.5 text-xs text-muted-foreground">{detail}</p>}</div></div>
}

function ProbabilityList({ values = {} }) {
  return <div className="space-y-2.5">{Object.entries(values).sort((a,b) => b[1] - a[1]).map(([name, value]) => <div key={name}><div className="mb-1 flex items-baseline justify-between gap-3 text-xs"><span className="font-medium">{pretty(name)}</span><span className="font-heading tabular-nums">{percent(value)}</span></div><div className="h-1.5 rounded-full bg-muted"><div className="h-full rounded-full bg-chart-3 transition-[width] duration-700" style={{ width: `${Math.max(0, Math.min(1,value)) * 100}%` }} /></div></div>)}</div>
}

function JevPanel({ jev }) {
  if (!jev) return <p className="rounded-xl border border-dashed p-5 text-sm text-muted-foreground">No classification was returned.</p>
  return <div className="space-y-5">
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">{[["Intent", pretty(jev.intent)], ["Urgency", pretty(jev.urgency)], ["Initial action", pretty(jev.action)], ["Intent fit", percent(jev.judgments.intent_fits_probability)]].map(([label, value]) => <div key={label} className="rounded-xl border bg-muted/30 p-3"><p className="text-xs text-muted-foreground">{label}</p><p className="mt-1 font-heading text-sm font-semibold">{value}</p></div>)}</div>
    <div className="grid gap-4 md:grid-cols-2"><div className="rounded-xl border p-4"><h3 className="mb-4 font-semibold">Intent probabilities</h3><ProbabilityList values={jev.judgments.intent_probabilities} /></div><div className="space-y-4"><div className="rounded-xl border p-4"><h3 className="mb-4 font-semibold">Urgency probabilities</h3><ProbabilityList values={jev.judgments.urgency_probabilities} /></div><div className="rounded-xl border p-4"><h3 className="mb-4 font-semibold">Risk judgments</h3><ProbabilityList values={jev.judgments.risk_probabilities} /></div></div></div>
    <div><h3 className="mb-2 font-semibold">Jev policy reasons</h3><ul className="space-y-1 text-sm text-muted-foreground">{jev.reasons.map((reason, i) => <li className="flex items-start gap-2" key={i}><CheckCircle size={16} className="mt-0.5 shrink-0 text-chart-5" />{reason}</li>)}</ul></div>
    <div className="flex flex-wrap items-center gap-3 border-t pt-3 text-xs text-muted-foreground"><Badge variant="outline">{jev.model}</Badge><span>Input: {jev.input_tokens.toLocaleString()} tokens</span><span>Output: {jev.output_tokens.toLocaleString()} tokens</span></div>
  </div>
}

function RetrievalPanel({ hits }) {
  if (!hits.length) return <p className="rounded-xl border border-dashed p-5 text-sm text-muted-foreground">No historical examples were retrieved.</p>
  return <div className="space-y-3">
    <p className="text-xs text-muted-foreground">Ranked by cosine similarity (not model confidence). Historical replies are not verified current policy.</p>
    <Accordion defaultValue={[]} multiple className="rounded-xl">
      {hits.map(hit => <AccordionItem key={hit.source_id} value={hit.source_id}>
        <AccordionTrigger className="items-center gap-3 hover:no-underline">
          <div className="flex min-w-0 flex-1 items-start gap-3"><span className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary/20 font-heading text-sm font-medium text-primary-foreground">{String(hit.rank).padStart(2, "0")}</span><div className="min-w-0 flex-1"><span className="line-clamp-2 text-sm font-semibold [overflow-wrap:anywhere]">{hit.customer_text}</span><span className="mt-1 flex flex-wrap items-center gap-2 text-xs font-normal text-muted-foreground">{hit.brand} · {hit.customer_language.toUpperCase()} → {hit.reply_language.toUpperCase()} {hit.used_in_draft && <Badge className="bg-primary/25 text-primary-foreground">Cited</Badge>}</span></div><span className="shrink-0 text-right font-heading text-sm font-semibold">{hit.cosine_similarity.toFixed(3)}<span className="block font-sans text-[10px] font-normal text-muted-foreground">similarity</span></span></div>
        </AccordionTrigger>
        <AccordionContent className="space-y-3">
          <div className="rounded-lg bg-muted p-3"><p className="mb-1 text-xs font-semibold">Historical reply</p><p className="whitespace-pre-wrap text-sm leading-relaxed [overflow-wrap:anywhere]">{hit.historical_reply}</p></div>
          <div><p className="mb-1 text-xs font-semibold">Full retrieved excerpt</p><p className="whitespace-pre-wrap text-sm leading-relaxed text-muted-foreground [overflow-wrap:anywhere]">{hit.excerpt}</p></div>
          <div className="flex flex-wrap gap-2 text-xs text-muted-foreground"><Badge variant="outline">Source {hit.source_id}</Badge><Badge variant="outline">Thread {hit.conversation_id}</Badge><Badge variant="outline">{hit.customer_created_at.slice(0,10)}</Badge>{hit.context_truncated && <Badge variant="outline">Context truncated</Badge>}{hit.attachment_or_link && <Badge variant="outline">Attachment / link referenced</Badge>}</div>
        </AccordionContent>
      </AccordionItem>)}
    </Accordion>
  </div>
}

function Results({ result, onContinue }) {
  const decision = result.decision
  const draft = result.draft
  const escalated = decision.requires_human_review
  async function copy() {
    try { await navigator.clipboard.writeText(draft.reply); toast.success("Draft copied") }
    catch { toast.error("Could not copy the draft. Select and copy the text manually.") }
  }
  return <div className="space-y-4 result-enter">
    {result.error && <div role="alert" className="flex gap-3 rounded-xl border border-destructive/30 bg-destructive/5 p-4 text-sm"><WarningCircle size={22} className="shrink-0 text-destructive" weight="fill" /><div><p className="font-semibold text-destructive">{pretty(result.error.stage)} failed</p><p className="mt-1 text-muted-foreground">{result.error.message} Available results are shown below.</p></div></div>}
    <Card className="rounded-2xl border p-5 shadow-none ring-0">
      <SectionTitle icon={GitBranch}>Final decision</SectionTitle>
      <div className={`flex items-center gap-3 rounded-xl border p-4 ${escalated ? "bg-muted/60" : "border-primary/50 bg-primary/15"}`}>
        {escalated ? <UserCircle className="shrink-0 text-foreground" size={32} weight="duotone" /> : <CheckCircle className="shrink-0 text-chart-5" size={32} weight="duotone" />}
        <div><p className="font-heading text-lg font-semibold">{escalated ? "Human review required" : "Auto-handle"}</p><p className="text-xs text-muted-foreground">{escalated ? "Escalation recommended; no ticket was created." : "The agent recommends a safe draft or general guidance."}</p></div>
      </div>
      <ul className="space-y-1.5 text-sm text-muted-foreground">{decision.reasons.map((reason, i) => <li key={i} className="flex items-start gap-2"><span className="mt-2 size-1.5 shrink-0 rounded-full bg-chart-3" />{reason}</li>)}</ul>
    </Card>
    <Card className="rounded-2xl border p-5 shadow-none ring-0">
      <div className="flex flex-wrap items-center justify-between gap-3"><SectionTitle icon={Sparkle} detail="Gemini-generated reply, not sent">Response draft</SectionTitle>{draft && <Button variant="outline" size="sm" onClick={copy}><Copy /> Copy</Button>}</div>
      {draft ? <><p className="whitespace-pre-wrap rounded-xl border bg-muted/30 p-4 text-sm font-medium leading-relaxed [overflow-wrap:anywhere]">{draft.reply}</p><div className="flex flex-wrap items-center gap-2"><Badge variant="outline">{pretty(draft.kind)}</Badge>{draft.source_ids.map(id => <Badge key={id} variant="outline">Source {id}</Badge>)}{draft.needs_human_review && <Badge variant="secondary">Gemini requests review</Badge>}</div>{draft.review_reason && <p className="text-xs text-muted-foreground">{draft.review_reason}</p>}</> : <p className="rounded-xl border border-dashed p-4 text-sm text-muted-foreground">No response draft was generated.</p>}
      <div className="flex flex-wrap gap-2"><Button variant="outline" onClick={() => onContinue(false)}><ChatCenteredText /> Continue with customer context</Button>{draft && !escalated && <Button variant="secondary" onClick={() => onContinue(true)}>Use draft as prior support turn <ArrowRight /></Button>}</div>
    </Card>
    <Card className="rounded-2xl border p-5 shadow-none ring-0">
      <Tabs defaultValue="jev" className="min-w-0 gap-4">
        <div className="flex flex-wrap items-center justify-between gap-2"><h2 className="font-heading text-lg font-semibold">Workflow evidence</h2><TabsList variant="default" className="h-10"><TabsTrigger value="jev" className="gap-1.5 px-3"><Brain /> Jev</TabsTrigger><TabsTrigger value="rag" className="gap-1.5 px-3"><Database /> RAG ({result.rag_results.length})</TabsTrigger></TabsList></div>
        <TabsContent value="jev" className="min-w-0"><JevPanel jev={result.jev} /></TabsContent>
        <TabsContent value="rag" className="min-w-0"><RetrievalPanel hits={result.rag_results} /></TabsContent>
      </Tabs>
    </Card>
  </div>
}

function Loading() {
  return <div role="status" aria-live="polite" className="space-y-4">
    <Card className="rounded-2xl border p-5 shadow-none ring-0"><div className="flex items-center gap-3"><SpinnerGap size={25} className="animate-spin text-chart-5" /><div><p className="font-heading font-semibold">Running the workflow</p><p className="text-xs text-muted-foreground">Waiting for classification, retrieval, generation and routing.</p></div></div><Skeleton className="h-20 rounded-xl" /><Skeleton className="h-4 w-2/3" /></Card>
    <Card className="rounded-2xl border p-5 shadow-none ring-0"><Skeleton className="h-5 w-40" /><Skeleton className="h-24 rounded-xl" /><Skeleton className="h-4 w-1/2" /></Card>
    <Card className="rounded-2xl border p-5 shadow-none ring-0"><Skeleton className="h-5 w-44" /><div className="grid grid-cols-2 gap-3">{Array.from({ length: 4 }, (_, i) => <Skeleton className="h-16 rounded-xl" key={i} />)}</div></Card>
  </div>
}

export default function Playground() {
  const [message, setMessage] = useState("")
  const [context, setContext] = useState([])
  const [contextText, setContextText] = useState("")
  const [contextRole, setContextRole] = useState("customer")
  const [editingContext, setEditingContext] = useState(false)
  const [result, setResult] = useState(null)
  const [submitted, setSubmitted] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState(null)
  const controller = useRef(null)
  const textRef = useRef(null)
  useEffect(() => () => controller.current?.abort(), [])
  const totalBytes = new TextEncoder().encode(message.trim() + context.map(turn => turn.text).join("")).length
  const canRun = !!message.trim() && totalBytes <= 24000 && context.length <= 50 && !loading

  async function submit(event) {
    event.preventDefault()
    if (!canRun || controller.current) return
    const input = { text: message.trim(), context: context.map(turn => ({ ...turn })) }
    const current = new AbortController()
    controller.current = current
    setLoading(true); setError(null); setResult(null); setSubmitted(input)
    try {
      const data = await runAgent(input.text, input.context, current.signal)
      if (current.signal.aborted) return
      setResult(data)
      if (data.error) toast.warning("Workflow needs human review", { description: data.error.message })
      else toast.success("Workflow completed")
    } catch (err) {
      if (!current.signal.aborted) { setError(err.message); toast.error("Request failed", { description: err.message }) }
    } finally {
      if (!current.signal.aborted) { setLoading(false); controller.current = null }
    }
  }
  function addContext() {
    const text = contextText.trim()
    if (!text || context.length >= 50) return
    setContext([...context, { role: contextRole, text }]); setContextText(""); setEditingContext(false)
  }
  function continueWith(includeDraft) {
    const turns = [...submitted.context, { role: "customer", text: submitted.text }]
    if (includeDraft) turns.push({ role: "support", text: result.draft.reply })
    if (turns.length > 50) { toast.error("Remove older context turns before continuing."); return }
    setContext(turns); setMessage(""); setResult(null); setSubmitted(null); setError(null); textRef.current?.focus()
    toast.success("Previous turn added as context")
  }
  function reset() {
    setMessage(""); setContext([]); setContextText(""); setEditingContext(false); setResult(null); setSubmitted(null); setError(null)
  }
  return <main className="site-width min-h-[calc(100vh-130px)] py-6 sm:py-8">
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><h1 className="font-heading text-3xl font-medium tracking-tight sm:text-4xl">Agent playground</h1><p className="mt-2 text-sm text-muted-foreground">Enter a customer message and inspect the actual reasoning signals, retrieved evidence and response.</p></div><Button variant="outline" className="h-9" disabled={loading} onClick={reset}><ArrowCounterClockwise /> New conversation</Button></div>
    <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)] xl:grid-cols-[minmax(0,370px)_minmax(0,1fr)]">
      <Card className="min-w-0 gap-5 rounded-2xl border p-5 shadow-none ring-0">
        <form onSubmit={submit} className="space-y-4">
          <SectionTitle icon={ChatCenteredText} detail="Current customer message">Input</SectionTitle>
          <div><label htmlFor="customer-message" className="mb-2 block text-sm font-semibold">Message</label><Textarea ref={textRef} id="customer-message" placeholder="e.g. How can I return a damaged item?" rows={4} maxLength={8000} className="min-h-28 resize-y rounded-xl text-sm" value={message} onChange={e => setMessage(e.target.value)} disabled={loading} /><div className="mt-1 text-right text-xs text-muted-foreground">{message.length}/8000</div></div>
          <div><p className="mb-2 text-xs font-semibold text-muted-foreground">Try a sample</p><div className="flex flex-col gap-1.5">{examples.map(example => <Button className="h-auto justify-start whitespace-normal rounded-lg px-3 py-2 text-left text-xs" key={example} variant="outline" type="button" disabled={loading} onClick={() => setMessage(example)}>{example}</Button>)}</div></div>
          <div className="space-y-3 border-t pt-4"><div className="flex items-center justify-between gap-2"><label className="text-sm font-semibold">Prior conversation <span className="text-muted-foreground">({context.length})</span></label><Button variant="ghost" size="sm" type="button" disabled={loading || context.length >= 50} onClick={() => setEditingContext(!editingContext)}><Plus /> Add turn</Button></div>
            {context.length === 0 && !editingContext && <p className="text-xs text-muted-foreground">Optional. Add earlier customer and support turns for a follow-up question.</p>}
            {context.map((turn, i) => <div key={i} className="rounded-lg border bg-muted/30 p-3"><div className="mb-1 flex items-center justify-between"><Badge variant="outline">{pretty(turn.role)}</Badge><Button variant="ghost" size="icon-xs" type="button" aria-label={`Remove turn ${i+1}`} disabled={loading} onClick={() => setContext(context.filter((_, j) => j !== i))}><Trash /></Button></div><p className="max-h-28 overflow-y-auto whitespace-pre-wrap text-sm [overflow-wrap:anywhere]">{turn.text}</p></div>)}
            {editingContext && <div className="space-y-2 rounded-xl border p-3"><div className="flex gap-2">{["customer","support"].map(role => <Button key={role} size="sm" type="button" variant={contextRole === role ? "default" : "outline"} disabled={loading} onClick={() => setContextRole(role)}>{pretty(role)}</Button>)}</div><Textarea aria-label="Prior conversation text" value={contextText} maxLength={8000} onChange={e => setContextText(e.target.value)} disabled={loading} placeholder="Earlier message..." /><Button type="button" size="sm" disabled={loading || !contextText.trim()} onClick={addContext}>Add to history</Button></div>}
          </div>
          {totalBytes > 24000 && <p className="text-xs text-destructive">The combined conversation exceeds the 24,000-byte limit.</p>}
          <Button type="submit" disabled={!canRun} className="h-11 w-full rounded-xl font-semibold">{loading ? <><SpinnerGap className="animate-spin" /> Running agent…</> : <>Run workflow <ArrowRight /></>}</Button>
          <p className="flex items-start gap-2 text-xs leading-relaxed text-muted-foreground"><Info size={16} className="mt-0.5 shrink-0" /> Your message is sent to AI providers. Use synthetic messages, not real private customer data.</p>
        </form>
      </Card>
      <section aria-label="Agent results" className="min-w-0">
        {submitted && <div className="mb-4 flex items-center gap-2 rounded-xl border bg-muted/40 p-3 text-sm"><ChatCenteredText size={19} className="shrink-0 text-chart-5" /><span className="font-semibold">Submitted:</span><span className="min-w-0 break-words">{submitted.text}</span></div>}
        {loading ? <Loading /> : result ? <Results key={submitted?.text} result={result} onContinue={continueWith} /> : error ? <Card role="alert" className="rounded-2xl border border-destructive/30 p-6 shadow-none ring-0"><WarningCircle size={32} weight="duotone" className="text-destructive" /><h2 className="font-heading text-xl font-semibold">Unable to run the agent</h2><p className="text-sm text-muted-foreground">{error}</p><Button variant="outline" className="w-fit" onClick={() => textRef.current?.focus()}>Back to message</Button></Card> : <Card className="empty-workspace min-h-[470px] items-center justify-center rounded-2xl border p-7 text-center shadow-none ring-0">
          <div className="grid size-16 place-items-center rounded-2xl border bg-background text-chart-5"><GitBranch size={35} weight="duotone" /></div><div><h2 className="font-heading text-2xl font-medium">Ready for your first query</h2><p className="mx-auto mt-2 max-w-sm text-sm leading-relaxed text-muted-foreground">Run a customer message to see the complete workflow output here.</p></div>
          <div className="grid w-full max-w-md grid-cols-2 gap-2 text-left sm:grid-cols-4">{[[Brain,"Classification"],[Database,"Retrieval"],[Sparkle,"Draft"],[GitBranch,"Decision"]].map(([Icon, label]) => <div key={label} className="flex flex-col items-center gap-2 rounded-xl border bg-card p-3 text-xs font-medium"><Icon size={21} weight="duotone" className="text-chart-5" />{label}</div>)}</div>
        </Card>}
      </section>
    </div>
  </main>
}
