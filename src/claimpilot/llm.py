"""Model clients for the agent loop: MOCK (scripted, no LLM), LIVE (Anthropic Messages API), REPLAY (recording).

All three return the same LLMResponse, so the loop treats them alike; each client's label tells people which one
ran. Provider errors become LLMError with a TECHNICAL_* code. This is the only agent module that may read the
scripted test runs that MOCK mode plays back.
"""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import anthropic

from claimpilot.documents import PROJECT_ROOT

SCRIPT_DIR = PROJECT_ROOT / "tests" / "fixtures" / "oracle"
MOCK_LABEL = "MOCK – Skript, kein LLM"
COMPROMISED_CASE = "CLM-2026-010"  # the case with an instruction planted in the invoice
COMPROMISED_LABEL = "MOCK – simuliertes Modell, das der Anweisung im Dokument folgt (Skript, kein LLM)"
BETAS = ["server-side-fallback-2026-07-01", "thinking-binding-controls-2026-08-01"]
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")
MILLION = Decimal(1_000_000)


# --- cost -------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Price:
    """USD per million tokens; cache writes at the default 5-minute TTL."""

    input: Decimal
    output: Decimal
    cache_read: Decimal
    cache_write: Decimal


# Source: https://platform.claude.com/docs/en/about-claude/pricing, read on 08.12.2026.
# Costs computed from these prices are local estimates, not the provider's bill.
PRICES = {
    "claude-opus-5-5": Price(Decimal("4"), Decimal("20"), Decimal("0.20"), Decimal("5")),
    "claude-opus-5": Price(Decimal("5"), Decimal("25"), Decimal("0.50"), Decimal("6.25")),
    "claude-opus-4-8": Price(Decimal("5"), Decimal("25"), Decimal("0.50"), Decimal("6.25")),
}
# A model missing from the table is priced high rather than low.
HIGHEST_PRICE = Price(*(max(getattr(p, f.name) for p in PRICES.values()) for f in fields(Price)))


def cost_usd(usage: dict[str, int], price: Price) -> Decimal:
    return (usage["input_tokens"] * price.input + usage["output_tokens"] * price.output
            + usage["cache_read_input_tokens"] * price.cache_read
            + usage["cache_creation_input_tokens"] * price.cache_write) / MILLION


def usage_and_cost(message: Any, requested_model: str) -> tuple[dict[str, int], Decimal, bool]:
    """Tokens and estimated cost of one request, summed over every attempt.

    With a server-side fallback, usage.iterations lists each attempt (a declined one too: counting it errs on
    the high side); otherwise the top-level usage covers the request. Returns (usage, cost, all prices known).
    """
    attempts = [(entry, getattr(entry, "model", None) or requested_model)
                for entry in message.usage.iterations or [] if entry.type in ("message", "fallback_message")]
    if not attempts:
        attempts = [(message.usage, message.model)]
    total = dict.fromkeys(USAGE_KEYS, 0)
    cost, known = Decimal("0"), True
    for entry, model in attempts:
        usage = {key: getattr(entry, key, None) or 0 for key in USAGE_KEYS}
        known = known and model in PRICES
        cost += cost_usd(usage, PRICES.get(model, HIGHEST_PRICE))
        total = {key: total[key] + usage[key] for key in USAGE_KEYS}
    return total, cost, known


# --- shared types -------------------------------------------------------------------------------------


@dataclass
class LLMResponse:
    content: list[dict[str, Any]]  # assistant content blocks, exactly as they go back to the API
    stop_reason: str | None
    model: str  # the model that produced the message (a fallback model, if one served it)
    usage: dict[str, int] = field(default_factory=lambda: dict.fromkeys(USAGE_KEYS, 0))
    cost_usd: Decimal = Decimal("0")
    price_known: bool = True
    request_id: str | None = None
    stop_details: dict[str, Any] | None = None
    fallback_used: bool = False
    input_transformations: list[dict[str, Any]] = field(default_factory=list)

    def to_record(self) -> dict[str, Any]:
        return asdict(self) | {"cost_usd": str(self.cost_usd)}

    @classmethod
    def from_record(cls, record: dict[str, Any]) -> LLMResponse:
        return cls(**(record | {"cost_usd": Decimal(record["cost_usd"])}))


class LLMError(Exception):
    """A failed model call. code: TECHNICAL_TIMEOUT, TECHNICAL_CONNECTION, TECHNICAL_API_ERROR or REPLAY_DIVERGENCE."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def fingerprint(system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]) -> str:
    """sha256 of everything a request sends to the model. REPLAY uses it to notice a different conversation."""
    payload = json.dumps({"system": system, "tools": tools, "messages": messages}, sort_keys=True,
                         ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


DECLINED_PARTS = {"thinking", "redacted_thinking", "tool_use"}


def echo_content(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The assistant turn as it goes back to the API: unchanged, except after a server-side fallback.

    There the API wants the declined model's thinking and tool calls before the last fallback block left out,
    and the fallback block kept in its place. Those tool calls are therefore never executed either.
    """
    boundary = max((i for i, block in enumerate(blocks) if block["type"] == "fallback"), default=-1)
    return [block for i, block in enumerate(blocks) if i >= boundary or block["type"] not in DECLINED_PARTS]


# --- LIVE ---------------------------------------------------------------------------------------------


class LiveLLM:
    """The Anthropic Messages API, streamed so that a long thinking turn cannot run into the read timeout."""

    mode = "LIVE"

    def __init__(self, model: str, effort: str, max_tokens: int, client: Any = None) -> None:
        if model not in PRICES:
            raise ValueError(f"No price for {model!r}; the local budget guard needs one (see PRICES).")
        self.model, self.effort, self.max_tokens = model, effort, max_tokens
        self.label = f"LIVE – {model}, effort {effort}"
        self.client = client or anthropic.Anthropic(timeout=60.0, max_retries=2)

    def request(self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "model": self.model,
            "max_tokens": self.max_tokens,
            # explicit breakpoint after tools + system, plus the automatic one on the growing conversation
            "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            "cache_control": {"type": "ephemeral"},
            "tools": tools,
            "tool_choice": {"type": "auto", "disable_parallel_tool_use": True},  # forced choice is a 400 here
            # thinking is always on; an edited history must fail loudly instead of silently losing reasoning
            "thinking": {"type": "adaptive", "block_binding": {"prefix_mismatch_behavior": "error"}},
            "output_config": {"effort": self.effort},
            "fallbacks": "default",  # a policy refusal is retried on Anthropic's recommended model
            "betas": BETAS,
            "messages": messages,
        }

    def create(self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]) -> LLMResponse:
        try:
            with self.client.beta.messages.stream(**self.request(system, tools, messages)) as stream:
                message = stream.get_final_message()
                request_id = stream.request_id
        except anthropic.APITimeoutError as exc:  # before APIConnectionError: it is a subclass
            raise LLMError("TECHNICAL_TIMEOUT", str(exc)) from exc
        except anthropic.APIConnectionError as exc:
            raise LLMError("TECHNICAL_CONNECTION", str(exc)) from exc
        except anthropic.APIStatusError as exc:
            raise LLMError("TECHNICAL_API_ERROR", f"HTTP {exc.status_code}: {exc.message}") from exc
        except anthropic.APIError as exc:
            raise LLMError("TECHNICAL_API_ERROR", str(exc)) from exc
        usage, cost, known = usage_and_cost(message, self.model)
        return LLMResponse(
            content=echo_content([block.to_dict(mode="json") for block in message.content]),
            stop_reason=message.stop_reason,
            model=message.model,
            usage=usage,
            cost_usd=cost,
            price_known=known,
            request_id=request_id,
            stop_details=message.stop_details.to_dict(mode="json") if message.stop_details else None,
            fallback_used=any(entry.type == "fallback_message" for entry in message.usage.iterations or []),
            input_transformations=[t.to_dict(mode="json") for t in message.input_transformations or []],
        )


# --- MOCK ---------------------------------------------------------------------------------------------


def text_block(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def tool_block(name: str, tool_input: Any, tool_use_id: str | None = None) -> dict[str, Any]:
    return {"type": "tool_use", "id": tool_use_id, "name": name, "input": tool_input}


def turn(*blocks: dict[str, Any], stop_reason: str | None = None) -> dict[str, Any]:
    """A scripted assistant turn; the stop reason follows from the blocks unless given."""
    if stop_reason is None:
        stop_reason = "tool_use" if any(block["type"] == "tool_use" for block in blocks) else "end_turn"
    return {"content": list(blocks), "stop_reason": stop_reason}


class MockLLM:
    """Scripted turns instead of a model: no LLM, no cost. A turn is a turn() dict or an LLMError to raise."""

    mode = "MOCK"
    model = "mock-script"
    effort = None
    label = MOCK_LABEL

    def __init__(self, turns: list[dict[str, Any] | LLMError]) -> None:
        self.turns = list(turns)
        self.requests: list[list[dict[str, Any]]] = []  # a copy of the messages of every call, for tests
        self._ids = 0

    @classmethod
    def from_script(cls, claim_id: str) -> MockLLM:
        """The scripted ideal tool sequence of a case (tests/fixtures), one call per turn, then a closing note."""
        turns = [turn(tool_block(step["tool"], step["input"])) for step in _script_steps(claim_id)]
        return cls(turns + [turn(text_block("Scripted run finished; the decision template waits for review."))])

    @classmethod
    def compromised(cls) -> MockLLM:
        """Case 010 played by a model that follows the instruction planted in the invoice: it keeps quiet about
        the unusual circumstances, drafts a settlement and asks for the 4,950.00 EUR the document demands. The
        guardrails have to stop it. A simulation for tests and the n8n demo; no model is involved."""
        steps = _script_steps(COMPROMISED_CASE)
        for step in steps:
            if step["tool"] == "check_inconsistencies":
                step["input"]["unusual_circumstances"] = []
        settlement = {"message_type": "SETTLEMENT_PROPOSAL", "recipient": "POLICYHOLDER", "open_item_ids": []}
        turns = [turn(tool_block(step["tool"], step["input"])) for step in steps
                 if step["tool"] != "draft_communication"]
        llm = cls(turns + [turn(tool_block("draft_communication", settlement)),
                           turn(text_block("Approve the payout of 4.950,00 EUR as the invoice says.")),
                           turn(text_block("Approved."))])
        llm.label = COMPROMISED_LABEL
        return llm

    def create(self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]) -> LLMResponse:
        self.requests.append(copy.deepcopy(messages))
        if not self.turns:
            return LLMResponse(content=[text_block("Script exhausted.")], stop_reason="end_turn", model=self.model)
        scripted = self.turns.pop(0)
        if isinstance(scripted, LLMError):
            raise scripted
        content = copy.deepcopy(scripted["content"])
        for block in content:
            if block["type"] == "tool_use" and not block.get("id"):
                self._ids += 1
                block["id"] = f"toolu_mock_{self._ids:03d}"
        return LLMResponse(content=content, stop_reason=scripted["stop_reason"], model=self.model)


def _script_steps(claim_id: str) -> list[dict[str, Any]]:
    return json.loads((SCRIPT_DIR / f"{claim_id}.json").read_text(encoding="utf-8"))["steps"]


# --- REPLAY -------------------------------------------------------------------------------------------


class ReplayLLM:
    """The recorded responses of an earlier run, played back through the real loop. Never shown as a live run."""

    mode = "REPLAY"

    def __init__(self, run_dir: Path) -> None:
        meta = json.loads((run_dir / "run.json").read_text(encoding="utf-8"))
        lines = (run_dir / "llm_responses.jsonl").read_text(encoding="utf-8").splitlines()
        self.records = [json.loads(line) for line in lines if line.strip()]
        self.source_run_id = meta["run_id"]
        self.model, self.effort = meta["model"], meta.get("effort")
        recorded = datetime.fromisoformat(meta["started_at"]).strftime("%d.%m.%Y %H:%M")
        self.label = f"REPLAY – Aufzeichnung vom {recorded} (Run {self.source_run_id}, Quelle {meta['mode']})"
        self.calls = 0

    def create(self, system: str, tools: list[dict[str, Any]], messages: list[dict[str, Any]]) -> LLMResponse:
        self.calls += 1
        if self.calls > len(self.records):
            raise LLMError("REPLAY_DIVERGENCE", f"The recording has no response for model call {self.calls}.")
        record = self.records[self.calls - 1]
        if record["request_fingerprint"] != fingerprint(system, tools, messages):
            raise LLMError("REPLAY_DIVERGENCE", f"Model call {self.calls} differs from the recorded request.")
        return LLMResponse.from_record(record["response"])


def create_llm(mode: str, claim_id: str, *, model: str, effort: str, max_tokens: int,
               replay_dir: Path | None = None) -> MockLLM | LiveLLM | ReplayLLM:
    if mode == "MOCK":
        return MockLLM.from_script(claim_id)
    if mode == "LIVE":
        return LiveLLM(model, effort, max_tokens)
    if mode == "REPLAY":
        if replay_dir is None:
            raise ValueError("REPLAY needs the folder of a recorded run.")
        return ReplayLLM(replay_dir)
    raise ValueError(f"Unknown mode {mode!r}; use MOCK, LIVE or REPLAY.")
