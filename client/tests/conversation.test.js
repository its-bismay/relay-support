import { test } from "node:test"
import assert from "node:assert/strict"
import { conversationBytes, conversationContext } from "../src/lib/conversation.js"

test("successful simulated conversation preserves customer/support order", () => {
  const runs = [
    { status: "complete", text: "Where is my order?", result: { decision: { requires_human_review: false }, draft: { reply: "Check tracking." } } },
    { status: "complete", text: "It says delivered.", result: { decision: { requires_human_review: true }, draft: { reply: "This needs review." } } },
  ]
  assert.deepEqual(conversationContext(runs), [
    { role: "customer", text: "Where is my order?" },
    { role: "support", text: "Check tracking." },
    { role: "customer", text: "It says delivered." },
  ])
})

test("failed, pending and partial requests do not become conversation context", () => {
  assert.deepEqual(conversationContext([
    { status: "failed", text: "one" },
    { status: "pending", text: "two" },
    { status: "partial", text: "three" },
  ]), [])
})

test("context size uses UTF-8 bytes rather than character count", () => {
  assert.equal(conversationBytes("  🙂  ", [{ role: "customer", text: "日本語" }]), 13)
})
