"""Own the reusable clients and serialize graph runs within one server process."""
from contextlib import ExitStack, contextmanager
from threading import Lock

from app.database.session import engine
from app.services.agent import AgentInput, AgentState, build_support_graph
from app.services.gemini import GeminiGenerator
from app.services.jev import JevClient
from app.services.jina import JinaEmbeddings
from app.services.retrieval import SupportRetriever


class AgentRunner:
    def __init__(self, graph):
        self.graph = graph
        self.lock = Lock()

    def run(self, data: AgentInput) -> AgentState:
        # Existing API rate limiters are mutable and per-client. Serializing
        # runs keeps them consistent across concurrent requests.
        with self.lock:
            return self.graph.invoke(data)


@contextmanager
def agent_runtime():
    with ExitStack() as stack:
        stack.callback(engine.dispose)
        jev = stack.enter_context(JevClient())
        jina = stack.enter_context(JinaEmbeddings())
        gemini = stack.enter_context(GeminiGenerator())
        graph = build_support_graph(jev, SupportRetriever(embeddings=jina, top_k=5), gemini)
        yield AgentRunner(graph)
