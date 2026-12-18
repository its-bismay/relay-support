/** A successful auto-handle draft is a simulated support turn, never a sent reply.
 * Failed/partial requests and escalated drafts do not become support history.
 */
export function conversationContext(runs) {
  return runs.flatMap(run => {
    if (run.status !== "complete") return []
    const turns = [{ role: "customer", text: run.text }]
    if (run.result?.draft && !run.result.decision.requires_human_review) {
      turns.push({ role: "support", text: run.result.draft.reply })
    }
    return turns
  })
}

export function conversationBytes(message, context) {
  return new TextEncoder().encode(message.trim() + context.map(turn => turn.text).join("")).length
}
