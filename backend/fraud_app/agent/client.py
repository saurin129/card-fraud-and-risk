from anthropic import AnthropicBedrock

from fraud_app.agent import stand_in
from fraud_app.agent.flow import Model
from fraud_app.config import AgentSettings


def make_client(settings: AgentSettings) -> tuple[Model | None, str]:
    """The client and the model name to record with each run."""
    if settings.agents == "bedrock":
        # Credentials come from the environment: a role on AWS, or a Bedrock key locally.
        # Retries are ours, because the SDK's could run past the time limit.
        client = AnthropicBedrock(aws_region=settings.aws_region, max_retries=0)
        return client, settings.agent_model
    if settings.agents == "stand-in":
        return stand_in.StandIn(), stand_in.NAME
    return None, "off"
