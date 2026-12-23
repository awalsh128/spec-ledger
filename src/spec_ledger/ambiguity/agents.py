"""The agent CLIs a search can sample with, and which one it uses."""

import hashlib
import json

from spec_ledger.ambiguity.claude_agent import CLAUDE
from spec_ledger.ambiguity.codex_agent import CODEX
from spec_ledger.ambiguity.copilot_agent import COPILOT
from spec_ledger.ambiguity.sampler import Sample
from spec_ledger.ambiguity.sampling_container import OUTPUT_LIMIT, AgentCli, build_image, run_session
from spec_ledger.config import ConfigError, SamplerChoice

DEFAULT_AGENT = CLAUDE
# A fixed list: a project's configuration may name one of these, never an image or a command, so a cloned
# project cannot send the person's sign-in elsewhere.
AGENTS = {cli.name: cli for cli in (CLAUDE, COPILOT, CODEX)}


def agent_named(name: str) -> AgentCli:
    """Raises ConfigError for a name that is not in the list."""
    if name not in AGENTS:
        raise ConfigError(f"sampler: unknown agent {name}: expected one of {', '.join(AGENTS)}")
    return AGENTS[name]


def choose_agent(configured: SamplerChoice | None, agent: str = "", model: str = "") -> SamplerChoice:
    """The flags' agent and model, then the configured ones, then the default agent.

    A configured model belongs to the configured agent, so naming another agent drops it. Raises ConfigError
    for an unknown agent, and for one that needs a model when none is named.
    """
    base = configured or SamplerChoice(DEFAULT_AGENT.name)
    if agent and agent != base.agent:
        base = SamplerChoice(agent)
    cli = agent_named(base.agent)
    model = model or base.model
    if cli.needs_model and not model:
        raise ConfigError(
            f"sampler: {cli.name} needs a model: add one to the sampler section, or use --model"
        )
    return SamplerChoice(cli.name, model)


def caveats() -> str:
    """One sentence for each agent that has a caveat, for the places that offer the choice."""
    return " ".join(f"{cli.label} is {cli.caveat}." for cli in AGENTS.values() if cli.caveat)


def sign_in_command(name: str) -> str:
    """For the person to run in their own terminal, once the image is built. Raises ConfigError."""
    return agent_named(name).sign_in_command


class AgentSampler:
    """A Sampler that runs each session of the chosen agent in a new container."""

    def __init__(self, choice: SamplerChoice, image: str | None = None, output_limit: int = OUTPUT_LIMIT):
        """Without an image, one is built before the first session. Raises ConfigError for an unknown name."""
        self._cli = agent_named(choice.agent)
        self._model = choice.model
        self._image = image
        self._output_limit = output_limit
        self.identity = _identity(self._cli, choice.model)

    def sample(self, prompt: str) -> Sample:
        """One session. Raises CannotStart when it fails, its log cannot be read, or it wrote too much."""
        if self._image is None:
            self._image = build_image(self._cli)
        return self._cli.read(
            run_session(self._cli, self._image, self._model, prompt, self._output_limit),
        )


def _identity(cli: AgentCli, model: str) -> str:
    """Changes with anything that could change a reply: the agent, its version, the model, how the image is
    made and the options passed."""
    setup = json.dumps([cli.dockerfile, cli.session])
    digest = hashlib.sha256(setup.encode()).hexdigest()[:12]
    return f"{cli.name} {cli.version}, {model or 'default model'}, setup {digest}"
