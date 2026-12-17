import { useEffect, useRef, useState } from "react"
import { ArrowCounterClockwise, ChatCenteredText, Brain, Database, Sparkle, GitBranch, CheckCircle, UserCircle, Pause, Play, VectorThree } from "@phosphor-icons/react"
import { Button } from "@/components/ui/button"

const nodes = [
  { id: "input", title: "Customer", sub: "Message", icon: ChatCenteredText, x: 7, y: 49, stage: 0, description: "The latest customer message and earlier conversation turns enter the workflow." },
  { id: "jev", title: "Jev", sub: "Classify", icon: Brain, x: 21, y: 29, stage: 1, description: "Classifies intent, urgency and risk signals. The application evaluates the resulting probabilities." },
  { id: "jina", title: "Jina", sub: "Embed query", icon: VectorThree, x: 36, y: 58, stage: 2, description: "Encodes the customer's message and conversation context in a multilingual vector." },
  { id: "pgvector", title: "pgvector", sub: "Top 5 matches", icon: Database, x: 50, y: 58, stage: 3, description: "Finds the five most similar historical customer and support conversations using cosine similarity." },
  { id: "gemini", title: "Gemini", sub: "Draft reply", icon: Sparkle, x: 64, y: 29, stage: 4, description: "Generates a response from the retrieved evidence, or drafts a safe acknowledgement for human review." },
  { id: "route", title: "Policy", sub: "Route", icon: GitBranch, x: 78, y: 49, stage: 5, description: "Applies the final routing rules. Gemini cannot override a required escalation." },
  { id: "auto", title: "General guidance", sub: "Draft ready", icon: CheckCircle, x: 93, y: 24, stage: 6, outcome: "auto", description: "The draft can be reviewed for ordinary support guidance. No message is sent automatically." },
  { id: "human", title: "Human review", sub: "Escalate", icon: UserCircle, x: 93, y: 78, stage: 6, outcome: "human", description: "Human review is recommended; this project does not create a support ticket." },
]

const edges = [
  ["input", "jev"], ["jev", "jina"], ["jina", "pgvector"], ["pgvector", "gemini"], ["gemini", "route"], ["route", "auto"], ["route", "human"],
]
const demos = [
  { title: "Return question", text: "How can I return an item?", outcome: "auto", states: ["Customer message received", "Classify an ordinary return question", "Embed the question and context", "Retrieve similar support conversations", "Draft general return guidance", "Evaluate escalation policy", "General guidance ready for review"] },
  { title: "Payment dispute", text: "I was charged twice for my order.", outcome: "human", states: ["Customer message received", "Identify a disputed payment", "Embed the question and context", "Retrieve similar support conversations", "Draft a safe acknowledgement", "Apply mandatory escalation", "Recommend human review"] },
  { title: "Multilingual follow-up", text: "¿Dónde puedo encontrar esa opción?", outcome: "auto", states: ["Spanish follow-up received", "Interpret the previous conversation", "Embed the multilingual context", "Retrieve related historical replies", "Draft a Spanish response", "Evaluate escalation policy", "General guidance ready for review"] },
]

function bezierPoint(points, t) {
  const a = 1 - t
  return {
    x: a ** 3 * points[0].x + 3 * a ** 2 * t * points[1].x + 3 * a * t ** 2 * points[2].x + t ** 3 * points[3].x,
    y: a ** 3 * points[0].y + 3 * a ** 2 * t * points[1].y + 3 * a * t ** 2 * points[2].y + t ** 3 * points[3].y,
  }
}

function WireCanvas({ stage, outcome, paused }) {
  const canvasRef = useRef(null)
  useEffect(() => {
    const canvas = canvasRef.current
    const parent = canvas.parentElement
    const ctx = canvas.getContext("2d")
    if (!ctx) return
    let frame, geometry = [], width, height
    const colors = getComputedStyle(document.documentElement)
    const idle = colors.getPropertyValue("--ring").trim()
    const active = colors.getPropertyValue("--chart-3").trim()
    const pulse = colors.getPropertyValue("--chart-5").trim()
    const surface = colors.getPropertyValue("--background").trim()
    function measure() {
      const rect = parent.getBoundingClientRect()
      width = rect.width; height = rect.height
      const ratio = window.devicePixelRatio || 1
      canvas.width = Math.round(width * ratio)
      canvas.height = Math.round(height * ratio)
      ctx.setTransform(ratio, 0, 0, ratio, 0, 0)
      const vertical = window.matchMedia("(max-width: 807px)").matches
      geometry = edges.map(([from, to]) => {
        const source = parent.querySelector(`[data-port="${from}"]`).getBoundingClientRect()
        const target = parent.querySelector(`[data-port="${to}"]`).getBoundingClientRect()
        const p0 = vertical ? { x: source.left + source.width / 2 - rect.left, y: source.bottom - rect.top } : { x: source.right - rect.left, y: source.top + source.height / 2 - rect.top }
        const p3 = vertical ? { x: target.left + target.width / 2 - rect.left, y: target.top - rect.top } : { x: target.left - rect.left, y: target.top + target.height / 2 - rect.top }
        const mid = vertical ? (p0.y + p3.y) / 2 : (p0.x + p3.x) / 2
        const points = vertical
          ? [p0, { x: p0.x, y: mid }, { x: p3.x, y: mid }, p3]
          : [p0, { x: mid, y: p0.y }, { x: mid, y: p3.y }, p3]
        return { points, target: nodes.find(node => node.id === to) }
      })
    }
    const start = performance.now()
    function draw(now) {
      ctx.clearRect(0, 0, width, height)
      for (const { points, target } of geometry) {
        const selected = !target.outcome || target.outcome === outcome
        const lit = selected && stage >= target.stage
        const moving = selected && stage === target.stage && !paused
        ctx.beginPath()
        ctx.moveTo(points[0].x, points[0].y)
        ctx.bezierCurveTo(points[1].x, points[1].y, points[2].x, points[2].y, points[3].x, points[3].y)
        ctx.strokeStyle = lit ? active : idle
        ctx.globalAlpha = lit ? 1 : .55
        ctx.lineWidth = lit ? 2.1 : 1.25
        ctx.stroke()
        ctx.globalAlpha = 1
        if (moving) {
          const t = Math.min(1, (now - start) / 750)
          const p = bezierPoint(points, t)
          ctx.beginPath(); ctx.arc(p.x, p.y, 5, 0, Math.PI * 2); ctx.fillStyle = surface; ctx.fill()
          ctx.beginPath(); ctx.arc(p.x, p.y, 3.5, 0, Math.PI * 2); ctx.fillStyle = pulse; ctx.fill()
        }
      }
      if (!paused && stage > 0 && stage <= 6 && now - start < 800) frame = requestAnimationFrame(draw)
    }
    function resize() { cancelAnimationFrame(frame); measure(); draw(performance.now()) }
    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(parent)
    return () => { observer.disconnect(); cancelAnimationFrame(frame) }
  }, [stage, outcome, paused])
  return <canvas className="workflow-wires" ref={canvasRef} aria-hidden="true" />
}

export default function PipelineGraph() {
  const [run, setRun] = useState({ scenario: 0, stage: 0 })
  const [paused, setPaused] = useState(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches)
  const [selected, setSelected] = useState(null)
  const demo = demos[run.scenario]
  const stage = run.stage
  const activeId = stage >= 6 ? demo.outcome : nodes[stage].id
  const focusedNode = nodes.find(node => node.id === (selected || activeId))
  useEffect(() => {
    if (paused) return
    const timer = setTimeout(() => {
      setRun(value => value.stage >= 8 ? { scenario: (value.scenario + 1) % demos.length, stage: 0 } : { ...value, stage: value.stage + 1 })
    }, stage >= 6 ? 1150 : 1050)
    return () => clearTimeout(timer)
  }, [paused, stage, run.scenario])

  function chooseScenario(index) {
    setRun({ scenario: index, stage: 0 })
    setSelected(null)
  }

  return <div className="workflow-demo">
    <div className="workflow-stage">
      <WireCanvas stage={stage} outcome={demo.outcome} paused={paused} />
      <div className="workflow-message"><ChatCenteredText size={17} weight="duotone" /><span key={demo.text}>{demo.text}</span></div>
      {nodes.map(node => {
        const Icon = node.icon
        const isPath = !node.outcome || node.outcome === demo.outcome
        const active = isPath && stage === node.stage
        const done = isPath && stage > node.stage
        const status = active ? "active" : done ? "done" : "waiting"
        return <button type="button" key={node.id} className={`workflow-node ${node.outcome ? "workflow-outcome" : ""} ${selected === node.id ? "workflow-selected" : ""}`} data-id={node.id} data-status={status} style={{ "--node-x": `${node.x}%`, "--node-y": `${node.y}%` }} onClick={() => { setSelected(node.id); setPaused(true) }} aria-label={`${node.title}: ${node.sub}. Inspect node`} aria-pressed={selected === node.id}>
          <span className="workflow-node-icon" data-port={node.id}>
            <Icon weight="duotone" />
            {done && <CheckCircle className="workflow-complete" weight="fill" />}
            {active && <span className="workflow-running" />}
          </span>
          <span className="workflow-node-name">{node.title}</span><span className="workflow-node-sub">{node.sub}</span>
        </button>
      })}
    </div>
    <div className="workflow-footer">
      <div className="workflow-toolbar">
        <div className="workflow-scenarios" aria-label="Choose illustrative support request">
          {demos.map((item, index) => <Button key={item.title} variant="ghost" size="sm" className="workflow-scenario rounded-lg h-8" aria-pressed={run.scenario === index} onClick={() => chooseScenario(index)}>{item.title}</Button>)}
        </div>
        <div className="workflow-playback">
          <span className="text-xs font-medium text-muted-foreground">Workflow simulation</span>
          <Button variant="ghost" size="icon-sm" aria-label="Replay example" onClick={() => chooseScenario(run.scenario)}><ArrowCounterClockwise /></Button>
          <Button variant="ghost" size="icon-sm" aria-label={paused ? "Play workflow animation" : "Pause workflow animation"} onClick={() => { setPaused(value => !value); setSelected(null) }}>{paused ? <Play weight="fill" /> : <Pause weight="fill" />}</Button>
        </div>
      </div>
      <div className="workflow-inspector">
        <div className="workflow-inspector-status"><span className={`workflow-status-dot ${paused ? "is-paused" : ""}`} /><p className="text-sm font-medium">{selected ? focusedNode.title : demo.states[Math.min(stage, 6)]}</p></div>
        {selected && <p className="text-sm leading-relaxed text-muted-foreground">{focusedNode.description}</p>}
      </div>
    </div>
  </div>
}
