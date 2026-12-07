"""The LLM tool-use loop across all servers, driven by the planner.

For each plan step:  LLM chooses tools -> permission/approval check -> route to server
-> wrap result as untrusted -> log -> back to the LLM.
A step that reports failure triggers a re-plan (up to cfg.max_replans).
"""
import json
import re
import time
from uuid import uuid4

from agent.config import AgentConfig
from agent.llm.llm_client import LLMClient
from agent.llm.prompts import build_system_prompt, step_instruction
from agent.mcp_client.tool_router import ToolRouter
from agent.observability.call_logger import CallLogger
from security.injection_guard import guard_result

from .approval_gate import DENIED, ApprovalGate
from .degradation import DegradationPolicy
from .history import ACTIVE_HISTORY_CHARS, ConversationHistory, trim_active
from .planner import Plan, Planner
from .tool_selector import ToolSelector

_PREFIX_RE = re.compile(r"^\s*STEP (?:DONE|FAILED)\s*:?\s*", re.IGNORECASE)


def _failed(text: str) -> bool:
    return text.strip().upper().startswith("STEP FAILED")


def _strip_prefix(text: str) -> str:
    return _PREFIX_RE.sub("", text, count=1).strip()


def _tool_result(tool_use_id: str, content: str, is_error: bool) -> dict:
    return {"type": "tool_result", "tool_use_id": tool_use_id, "content": content, "is_error": is_error}


class AgentLoop:
    def __init__(
        self,
        *,
        cfg: AgentConfig,
        llm: LLMClient,
        router: ToolRouter,
        planner: Planner,
        selector: ToolSelector,
        gate: ApprovalGate,
        policy: DegradationPolicy,
        logger: CallLogger,
        context: str = "",
    ):
        self.cfg, self.llm, self.router, self.planner = cfg, llm, router, planner
        self.selector, self.gate, self.policy, self.logger = selector, gate, policy, logger
        self.context = context
        self.messages: list[dict] = []
        self.history = ConversationHistory()
        self._task = ""
        self._trimmed = False

    async def run(self, task: str) -> str:
        self._task = task
        self._trimmed = False
        try:
            answer = await self._run(task)
            self.history.remember_turn(task, answer)
            return answer
        finally:
            self.messages.clear()
            self._task = ""

    async def _run(self, task: str) -> str:
        system = build_system_prompt(self.policy.unavailable_servers(), self.context)
        tools = self.selector.select(task, self.router.tools())
        if not tools:
            return "No tools are available right now (servers are down or access is denied)."
        tool_defs = [t.to_llm() for t in tools]

        plan = await self.planner.draft(self.history.with_request(task), tools)
        self._show_plan("Plan", plan)
        self.logger.event("plan", step_count=len(plan.steps))

        final: str | None = None
        replans = 0
        first = True
        while (step := plan.next_pending()) is not None:
            is_last = plan.is_last(step)
            print(f"\n[step {step.id}] {step.description}")
            text = await self._tool_loop(
                system, tool_defs, step_instruction(task, plan.as_text(), step, is_last, first)
            )
            first = False

            if _failed(text):
                step.status, step.result = "failed", _strip_prefix(text)
                self.logger.event("step_failed", step=step.id)
                if replans >= self.cfg.max_replans:
                    return self._give_up(plan, step.result)
                replans += 1
                plan = await self.planner.replan(self.history.with_request(task), plan, step, tools)
                self._show_plan("Revised plan", plan)
                self.logger.event("replan", step_count=len(plan.steps))
                continue

            step.status, step.result = "done", _strip_prefix(text)
            if is_last:
                final = step.result or text

        if final is None:
            final = await self._tool_loop(
                system,
                tool_defs,
                "All steps are finished. Write the final answer for the user. "
                "Do not call more tools unless essential.",
            )
        return final

    async def _tool_loop(self, system: str, tool_defs: list[dict], user_text: str) -> str:
        self.messages.append({"role": "user", "content": user_text})
        for _ in range(self.cfg.max_tool_rounds):
            self._trimmed = trim_active(self.messages) or self._trimmed
            context = self.history.context(self._task if self._trimmed else "")
            messages = [{"role": "user", "content": context}, *self.messages] if context else self.messages
            resp = await self.llm.complete(system, messages, tool_defs)
            self.messages.append({"role": "assistant", "content": resp.content})

            uses = [b for b in resp.content if b.type == "tool_use"]
            if not uses:
                return "".join(b.text for b in resp.content if b.type == "text").strip()

            if resp.stop_reason != "tool_use":
                # Cut off mid tool call (e.g. max_tokens): the arguments may be incomplete, so don't
                # run them, but every tool_use still needs a tool_result or the history is invalid.
                results = [
                    _tool_result(b.id, "Your response was cut off before this call was complete. "
                                 "It was not run. Try again with shorter arguments.", True)
                    for b in uses
                ]
                self.messages.append({"role": "user", "content": results})
                continue

            result_budget = max(1, ACTIVE_HISTORY_CHARS // (3 * len(uses)))
            results = [await self._run_tool_call(b, result_budget) for b in uses]
            self.messages.append({"role": "user", "content": results})
        return "STEP FAILED: too many tool rounds without finishing."

    async def _run_tool_call(self, block, result_budget: int = ACTIVE_HISTORY_CHARS) -> dict:
        args = block.input if isinstance(block.input, dict) else {}
        info = self.router.resolve(block.name)
        if info is None:
            msg = f"Unknown or not-permitted tool '{block.name}'. Use only the tools you were given."
            return _tool_result(block.id, msg, True)

        operation_id = None
        if info.trusted and not info.read_only and "operation_id" in info.input_schema.get("properties", {}):
            operation_id = args.get("operation_id")
            if operation_id is None:
                operation_id = uuid4().hex
                args = {**args, "operation_id": operation_id}

        if not isinstance(operation_id, str) or not re.fullmatch(r"[0-9a-f]{32}", operation_id):
            operation_id = None
        reference = operation_id or block.id

        print(f"  → {info.namespaced} {json.dumps(args, default=str)[:120]}")

        approval = "auto"
        needs_approval = self.gate.needs_approval(info)
        if needs_approval:
            approval = await self.gate.request(info, args)
            if approval == DENIED:
                self.history.remember_action(info.namespaced, reference, "denied", operation_id)
                self.logger.record_call(
                    server=info.server, tool=info.name, is_error=True, latency_ms=0, approval=DENIED,
                )
                return _tool_result(
                    block.id,
                    "The user denied this action. Do not retry it. Continue with other work or ask "
                    "the user what they would prefer.",
                    True,
                )

        if needs_approval:
            self.history.remember_action(info.namespaced, reference, "unconfirmed", operation_id)
        start = time.perf_counter()
        result = await self.policy.call(info, args)
        if needs_approval and not result.is_error:
            self.history.remember_action(info.namespaced, reference, "applied", operation_id)
        if info.trusted and info.read_only and info.name == "get_operation_status" and not result.is_error:
            self._remember_lookup(info.server, args, result.text)
        latency_ms = int((time.perf_counter() - start) * 1000)

        guarded = guard_result(info.server, info.name, result.text, min(self.cfg.max_result_chars, result_budget))
        if guarded.flagged:
            print(f"  ⚠ result from {info.namespaced} looks like it contains instructions (treated as data)")
        print(f"    {'✗' if result.is_error else '✓'} {latency_ms} ms")

        self.logger.record_call(
            server=info.server, tool=info.name,
            is_error=result.is_error, latency_ms=latency_ms, approval=approval,
            flagged=guarded.flagged or None,
        )
        output = guarded.text
        if operation_id:
            output += f"\nOperation ID: {operation_id}"
            if result.is_error:
                output += (
                    f". Check {info.server}__get_operation_status with tool={info.name} and this ID. "
                    "If retrying the same write, keep the same ID and arguments."
                )
        return _tool_result(block.id, output, result.is_error)

    def _remember_lookup(self, server: str, args: dict, text: str) -> None:
        operation_id = args.get("operation_id")
        if not isinstance(operation_id, str) or not re.fullmatch(r"[0-9a-f]{32}", operation_id):
            return
        try:
            outcome = json.loads(text)
        except json.JSONDecodeError:
            return
        if not isinstance(outcome, dict) or outcome.get("status") != "applied":
            return
        tool = args.get("tool", "create_event")
        if isinstance(tool, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", tool):
            self.history.remember_action(f"{server}__{tool}", operation_id, "applied", operation_id)

    @staticmethod
    def _show_plan(label: str, plan: Plan) -> None:
        print(f"\n{label}:")
        for s in plan.steps:
            mark = "✓" if s.status == "done" else " "
            print(f"  {mark} {s.id}. {s.description}")

    @staticmethod
    def _give_up(plan: Plan, reason: str) -> str:
        done = [s for s in plan.steps if s.status == "done"]
        done_text = "\n".join(f"- {s.description}: {s.result}" for s in done) or "- (nothing completed)"
        return f"I wasn't able to finish everything.\n\nCompleted:\n{done_text}\n\nProblem: {reason}"