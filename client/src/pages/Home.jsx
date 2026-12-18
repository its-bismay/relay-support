import { useEffect, useRef, useState } from "react"
import { useNavigate } from "react-router-dom"
import { ArrowRight, ArrowUpRight, Brain, Database, GitBranch, Sparkle, CheckCircle, ChatCenteredText, GlobeHemisphereWest, VectorThree, UserCircle, Code, MagnifyingGlass } from "@phosphor-icons/react"
import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { Badge } from "@/components/ui/badge"
import PipelineGraph from "@/components/PipelineGraph"
import { Reveal } from "@/components/Reveal"
import evaluation from "@/data/evaluation-results.json"

const checks = [
  { name: "Agent & Gemini", count: 15 },
  { name: "FastAPI", count: 10 },
  { name: "Jev policy", count: 10 },
  { name: "Retrieval", count: 3 },
  { name: "Evaluation", count: 5 },
]
const services = [
  { name: "Jev", title: "Understand the request", description: "Identify intent, urgency and risk. Structured probabilities make the classification and escalation policy inspectable.", icon: Brain },
  { name: "Jina + pgvector", title: "Retrieve grounded context", description: "Multilingual 1,024-dimensional embeddings retrieve the five closest historical customer–support pairs by cosine similarity.", icon: Database },
  { name: "Gemini", title: "Draft a useful reply", description: "Generate a contextual response in the customer's language, cite retrieved evidence, or write a safe acknowledgement when review is required.", icon: Sparkle },
  { name: "LangGraph", title: "Keep the human in control", description: "Orchestrate classification, retrieval, generation and routing. A required escalation cannot be overridden by the generator.", icon: GitBranch },
]

function EvidenceVisual({ active }) {
  if (active === 0) return <div className="demo-visual demo-jev">
    <div className="demo-window">
      <div className="demo-window-header"><Brain size={19} weight="duotone" /><span>Jev classification</span><Badge variant="outline">Example</Badge></div>
      <div className="demo-window-body">
        <div className="demo-input"><ChatCenteredText size={18} /><span>I was charged twice for my order.</span></div>
        <div className="demo-field-row"><span>Intent</span><strong>Payment</strong></div>
        <div className="demo-field-row"><span>Urgency</span><strong>High</strong></div>
        <div className="demo-field-row"><span>Risk signal</span><strong>Payment dispute</strong></div>
        <div className="demo-result"><UserCircle size={22} weight="duotone" /><div><strong>Escalate</strong><p>Requires human investigation</p></div></div>
      </div>
    </div>
    <div className="demo-orbit orbit-one" /><div className="demo-orbit orbit-two" />
  </div>
  if (active === 1) return <div className="demo-visual demo-retrieval">
    <div className="demo-vector-input"><MagnifyingGlass size={20} /><span>How do I return a product?</span></div>
    <div className="demo-retrieval-chain"><div className="demo-vector-points">{Array.from({ length: 35 }, (_, i) => <span key={i} style={{ "--dot-index": i, opacity: [.3,.6,.9,.45][i%4] }} />)}</div><ArrowRight size={24} /><div className="demo-db"><Database size={30} weight="duotone" /><span>pgvector</span></div><ArrowRight size={24} /></div>
    <div className="demo-retrieval-results">{[1,2,3,4,5].map((rank) => <div key={rank} style={{ "--item-delay": `${rank*65}ms` }}><span className="demo-rank">{String(rank).padStart(2,"0")}</span><span>Historical customer–reply pair</span><div className="demo-line" style={{ width: `${100-rank*10}%` }} /></div>)}</div>
    <span className="demo-caption">Illustrative ranking · cosine similarity</span>
  </div>
  if (active === 2) return <div className="demo-visual demo-gemini">
    <div className="demo-window">
      <div className="demo-window-header"><Sparkle size={20} weight="duotone" /><span>Generated response</span><Badge variant="outline">Example</Badge></div>
      <div className="demo-window-body">
        <div className="demo-input"><ChatCenteredText size={18} /><span>¿Dónde encuentro la opción de devolución?</span></div>
        <div className="demo-answer"><Sparkle size={19} weight="duotone" /><p>Consulta los detalles de tu pedido para ver las opciones de devolución disponibles.</p></div>
        <div className="demo-citation"><Database size={16} /> Historical source 01 <ArrowUpRight size={13} /></div>
        <div className="demo-field-row"><span>Response kind</span><strong>General guidance</strong></div><div className="demo-field-row"><span>Language</span><strong>Spanish</strong></div>
      </div>
    </div>
  </div>
  return <div className="demo-visual demo-langgraph">
    <div className="demo-langgraph-top"><GitBranch size={25} weight="duotone" /><span className="font-heading font-semibold">Support workflow</span></div>
    <div className="demo-flow">
      {[["Classify", Brain], ["Retrieve", Database], ["Generate", Sparkle], ["Route", GitBranch]].map(([label, Icon], index) => <div key={label} className="demo-flow-unit"><div className="demo-flow-node" style={{ "--item-delay": `${index*180}ms` }}><Icon size={25} weight="duotone" /><span>{label}</span></div>{index < 3 && <span className="demo-flow-link"><ArrowRight size={17} /></span>}</div>)}
    </div>
    <div className="demo-flow-branches"><div><CheckCircle size={22} weight="duotone" /> Draft for review</div><div><UserCircle size={22} weight="duotone" /> Human review</div></div>
    <span className="demo-caption">Deterministic policy governs the final route</span>
  </div>
}

const stackFallbackQuery = "(max-width: 820px), (max-height: 600px), (prefers-reduced-motion: reduce)"

function StackShowcase() {
  const [active, setActive] = useState(0)
  const trackRef = useRef(null)
  const showcaseRef = useRef(null)

  useEffect(() => {
    const track = trackRef.current
    const showcase = showcaseRef.current
    const fallback = window.matchMedia(stackFallbackQuery)
    let frame = 0

    function update() {
      frame = 0
      if (fallback.matches) return
      const distance = track.offsetHeight - showcase.offsetHeight
      if (distance <= 0) return
      const stickyTop = parseFloat(getComputedStyle(showcase).top)
      const progress = (stickyTop - track.getBoundingClientRect().top) / distance
      const next = Math.max(0, Math.min(services.length - 1, Math.floor(progress * services.length)))
      setActive(next)
    }

    function scheduleUpdate() {
      if (!frame) frame = window.requestAnimationFrame(update)
    }

    window.addEventListener("scroll", scheduleUpdate, { passive: true })
    window.addEventListener("resize", scheduleUpdate)
    fallback.addEventListener("change", scheduleUpdate)
    const observer = new ResizeObserver(scheduleUpdate)
    observer.observe(track)
    observer.observe(showcase)
    scheduleUpdate()

    return () => {
      window.removeEventListener("scroll", scheduleUpdate)
      window.removeEventListener("resize", scheduleUpdate)
      fallback.removeEventListener("change", scheduleUpdate)
      observer.disconnect()
      window.cancelAnimationFrame(frame)
    }
  }, [])

  function scrollToService(index) {
    const track = trackRef.current
    const showcase = showcaseRef.current
    const distance = track.offsetHeight - showcase.offsetHeight
    const stickyTop = parseFloat(getComputedStyle(showcase).top)
    const start = window.scrollY + track.getBoundingClientRect().top - stickyTop
    window.scrollTo({ top: start + distance * (index + 0.25) / services.length, behavior: "smooth" })
  }

  return <section className="home-section site-width" id="components">
    <Reveal className="editorial-heading"><h2>Understand every step.<br /><span className="text-muted-foreground">Not just the final answer.</span></h2><p>Four dedicated services connect to form a single auditable agent workflow.</p></Reveal>
    <div ref={trackRef} className="stack-scroll-track" style={{ "--stack-steps": services.length }}>
      <div ref={showcaseRef} className="stack-showcase">
        <div className="stack-list" aria-label="Workflow components">{services.map((service, i) => {
          const Icon = service.icon
          return <button type="button" key={service.name} className={`stack-item ${i === active ? "stack-active" : ""}`} aria-current={i === active ? "step" : undefined} onClick={() => scrollToService(i)}>
            <span className="stack-item-icon"><Icon size={25} weight="duotone" /></span><span className="stack-item-copy"><strong>{service.name}</strong><span>{service.title}</span></span><ArrowRight size={19} className="stack-arrow" />
          </button>
        })}<div className="stack-description">{services.map((service, i) => <p key={service.name} className={i === active ? "is-active" : ""} aria-hidden={i !== active}>{service.description}</p>)}</div></div>
        <div className="stack-panel">{services.map((service, i) => <div key={service.name} className={`stack-visual-slot ${i === active ? "is-active" : ""}`} aria-hidden={i !== active}><EvidenceVisual active={i} /></div>)}</div>
      </div>
    </div>
    <div className="stack-sequential">{services.map((service, i) => {
      const Icon = service.icon
      return <Reveal className="stack-sequential-card" key={service.name}>
        <div className="stack-sequential-copy">
          <div className="stack-item stack-active"><span className="stack-item-icon"><Icon size={25} weight="duotone" /></span><span className="stack-item-copy"><strong>{service.name}</strong><span>{service.title}</span></span></div>
          <p>{service.description}</p>
        </div>
        <div className="stack-panel"><EvidenceVisual active={i} /></div>
      </Reveal>
    })}</div>
    <Reveal className="stack-foundation"><Code size={18} /><span>FastAPI</span><span>LangChain</span><span>PostgreSQL</span><span>React</span></Reveal>
  </section>
}

function GoldenEvaluation() {
  const complete = evaluation.status === "complete"
  const routing = evaluation.routing_confusion
  const percentage = (count, total = evaluation.total) => total ? Math.round(count / total * 100) : 0
  return <Reveal><Card className="home-stat-panel holdout-panel golden-panel">
    <div className="golden-heading">
      <div><h3 className="font-heading text-2xl font-semibold">Human-verified golden set</h3><p className="mt-2 text-sm text-muted-foreground">Held out from the retrieval database · Live agent runs</p></div>
      <div className="flex items-center gap-3"><span className="font-heading text-3xl font-medium tabular-nums">{evaluation.completed}/{evaluation.total}</span><Badge variant="outline">{complete ? "Complete" : "In progress"}</Badge></div>
    </div>
    {complete ? <>
      <div className="golden-columns">
        <div className="golden-results">
          {[["Intent accuracy", evaluation.metrics.intent], ["Urgency accuracy", evaluation.metrics.urgency], ["Jev routing", evaluation.metrics.jev_routing], ["Final routing", evaluation.metrics.final_routing], ...(evaluation.all_labels_correct == null ? [] : [["All three labels correct", evaluation.all_labels_correct]])].map(([label, count]) => <div key={label}>
            <div className="flex justify-between gap-3 text-sm"><span className="font-semibold">{label}</span><span className="font-heading tabular-nums">{count}/{evaluation.total} · {percentage(count)}%</span></div>
            <div className="golden-track"><span style={{ width: `${percentage(count)}%` }} /></div>
          </div>)}
        </div>
        <div className="golden-routing">
          <div className="golden-recall"><div><p className="text-sm font-semibold">Required escalations caught</p><strong className="font-heading text-4xl tabular-nums">{percentage(evaluation.escalation.caught, evaluation.escalation.expected)}%</strong></div><span className="font-heading text-lg">{evaluation.escalation.caught}/{evaluation.escalation.expected}</span></div>
          {routing && <div className="golden-confusion" aria-label="Final routing confusion matrix">
            <span /><span>Human review</span><span>Guidance</span>
            <span>Review required</span><strong className="golden-cell correct">{routing.true_escalations}</strong><strong className="golden-cell">{routing.missed_escalations}</strong>
            <span>Guidance sufficient</span><strong className="golden-cell">{routing.unnecessary_escalations}</strong><strong className="golden-cell correct">{routing.correct_guidance}</strong>
          </div>}
          {routing && <p className="text-xs leading-relaxed text-muted-foreground">{routing.missed_escalations} missed escalations · {routing.unnecessary_escalations} unnecessary escalations</p>}
        </div>
      </div>
      <div className="golden-footer">
        <div><strong>{evaluation.top_five}/{evaluation.total}</strong><span>Top-five retrieval available</span></div>
        {evaluation.draft_kinds && <div><strong>{Object.values(evaluation.draft_kinds).reduce((sum, count) => sum + count, 0)}/{evaluation.total}</strong><span>Structured drafts generated</span></div>}
        {evaluation.draft_kinds && <div className="golden-drafts">{Object.entries(evaluation.draft_kinds).map(([kind, count]) => <span key={kind}>{count} {kind.replaceAll("_", " ")}</span>)}</div>}
      </div>
      <p className="text-xs leading-relaxed text-muted-foreground">Retrieval availability is not relevance. Draft quality has not been human-scored. {evaluation.methodology_note}</p>
    </> : <p className="text-sm text-muted-foreground">Accuracy figures appear when all live cases complete.</p>}
  </Card></Reveal>
}

function Verification() {
  return <section className="home-verification" id="verification"><div className="site-width home-section">
    <Reveal className="editorial-heading"><h2>Tested at every layer.</h2><p>Backend checks, synthetic triage trials and a separate human-reviewed golden set.</p></Reveal>
    <GoldenEvaluation />
    <div className="verification-secondary">
      <Reveal className="verification-panel">
        <div className="verification-headline"><div><p className="font-heading text-xs font-semibold tracking-widest uppercase">Automated backend tests</p><p className="verification-number">43<span>/43</span></p></div><div className="verification-status"><CheckCircle size={24} weight="fill" /><span>All checks passed</span></div></div>
        <div className="verification-matrix">{checks.map((group, index) => <div className="verification-row" key={group.name}><span className="font-semibold">{group.name}</span><div className="verification-cells">{Array.from({ length: group.count }, (_, i) => <span className="verification-cell" style={{ "--item-delay": `${index*85+i*22}ms` }} key={i}><CheckCircle weight="fill" size={15} /></span>)}</div><span className="font-heading tabular-nums">{group.count}/{group.count}</span></div>)}</div>
        <div className="verification-bottom">Includes real PostgreSQL retrieval and API contract tests with simulated AI provider responses.</div>
      </Reveal>
      <Reveal delay={90}><Card className="home-stat-panel h-full justify-center gap-6"><div><h3 className="font-heading text-xl font-semibold">Jev synthetic follow-up trial</h3><p className="mt-2 text-sm text-muted-foreground">Seven cases · separate from golden set</p></div><div className="trial-results">{[["Intent",7],["Urgency",6],["Routing",6]].map(([label, count]) => <div key={label}><div className="flex justify-between gap-3 text-sm"><span className="font-semibold">{label}</span><span className="font-heading">{count}/7</span></div><div className="trial-track">{Array.from({length:7},(_,i)=><span key={i} className={i<count?"check-on":""} style={{"--item-delay":`${i*55}ms`}} />)}</div></div>)}</div></Card></Reveal>
    </div>
  </div></section>
}

function Dataset() {
  return <section className="home-section site-width" id="dataset">
    <Reveal className="editorial-heading"><h2>Built on real support conversations.</h2><p>A focused multilingual subset of Customer Support on Twitter, with AmazonHelp conversations from 2017.</p></Reveal>
    <div className="dataset-layout">
      <Reveal className="dataset-graphic">
        <div className="dataset-paper paper-back" /><div className="dataset-paper paper-middle" /><div className="dataset-paper paper-front">
          <div className="dataset-paper-header"><ChatCenteredText size={20} weight="duotone" /><span>Illustrative conversation</span><Badge variant="outline">EN</Badge></div>
          <div className="dataset-bubble">How do I find the tracking information?</div>
          <div className="dataset-bubble dataset-support">Check the details of your order for available tracking updates.</div>
          <div className="dataset-bubble">What if the status says delivered?</div>
          <div className="dataset-thread-details"><span><GlobeHemisphereWest size={16} /> Language</span><span><GitBranch size={16} /> Parent links</span><span><VectorThree size={16} /> Embeddings</span></div>
        </div>
      </Reveal>
      <Reveal className="dataset-info" delay={90}>
        <div className="dataset-metric-grid">{[["1,000","Historical threads"],["4,281","Conversation messages"],["1,753","Indexed retrieval pairs"],["50","Held-out cases"]].map(([value,label])=><div key={label}><strong>{value}</strong><span>{label}</span></div>)}</div>
        <p>Conversation history and language metadata are preserved. Historical replies are examples, not verified current support policies.</p>
        <a className="dataset-link" href="https://www.kaggle.com/datasets/thoughtvector/customer-support-on-twitter" target="_blank" rel="noreferrer">Explore the original dataset <ArrowUpRight size={16} /></a>
      </Reveal>
    </div>
  </section>
}

export default function Home() {
  const navigate = useNavigate()
  return <main className="home-page">
    <section className="home-hero">
      <div className="site-width">
        <div className="home-hero-copy">
          <h1>AI customer support,<br /> <span>without the guesswork.</span></h1>
        </div>
        <div className="home-hero-graph"><PipelineGraph /></div>
      </div>
    </section>
    <Verification />
    <StackShowcase />
    <Dataset />
    <section className="site-width home-section"><Reveal className="home-final-cta"><div><h2>Follow a real agent run.</h2><p>Inspect intent, retrieval results and the final decision in the playground.</p></div><Button size="lg" className="h-12 rounded-xl px-5 font-semibold" onClick={() => navigate("/playground")}>Open playground <ArrowRight /></Button></Reveal></section>
  </main>
}
