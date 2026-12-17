"""One complete workflow request, with intermediate results for the UI."""
from fastapi import APIRouter, Request, Response

from app.schemas.agent import AgentRequest, AgentResponse

router = APIRouter(prefix="/api/agent", tags=["Support agent"])


@router.post("/run", response_model=AgentResponse)
def run_agent(payload: AgentRequest, request: Request, response: Response) -> AgentResponse:
    response.headers["Cache-Control"] = "no-store"
    state = request.app.state.agent_runner.run(payload.model_dump())
    return AgentResponse.from_state(state)
