const apiUrl = (import.meta.env.VITE_API_URL || "http://127.0.0.1:8000").replace(/\/+$/, "")

export async function runAgent(customerText, priorContext, signal) {
  let response
  try {
    response = await fetch(`${apiUrl}/api/agent/run`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ customer_text: customerText, prior_context: priorContext }),
      signal,
    })
  } catch (error) {
    if (error.name === "AbortError") throw error
    throw new Error("Could not reach the support agent API. Check that the backend is running and the API URL is correct.", { cause: error })
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    const message = Array.isArray(detail) ? detail.map((item) => item.msg).join("; ") : typeof detail === "string" ? detail : null
    throw new Error(message || `The API returned HTTP ${response.status}.`)
  }
  if (!data?.decision || !Array.isArray(data.rag_results)) throw new Error("The API returned an unexpected response.")
  return data
}
