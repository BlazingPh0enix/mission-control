"""Chat loop: tool calling, automatic build evaluation, one self-correction round."""
import json
import re
from pathlib import Path
from types import SimpleNamespace

from pydantic import ValidationError

from . import llm
from .config import settings
from .knowledge import KnowledgeBase
from .models import Build, BuildReport
from .parts.db import PartsDB, ensure_parts_db
from .storage.user_db import UserDB
from .tools import delta_v
from .tools.registry import make_tools, tool_schemas
from .tools.textcalls import recover_tool_calls

PROMPT_PATH = Path(__file__).parent / "prompts" / "system.md"
JSON_BLOCK = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


def extract_build(text: str) -> tuple[Build | None, str | None]:
    blocks = JSON_BLOCK.findall(text or "")
    if not blocks:
        return None, None
    try:
        return Build.model_validate_json(blocks[-1]), None
    except ValidationError as exc:
        return None, f"The build JSON is invalid: {exc.errors()[:3]}"


def _trim(history, keep: int = 10) -> list[dict]:
    out = []
    for msg in history or []:
        if not isinstance(msg, dict) or msg.get("role") not in ("user", "assistant"):
            continue
        content = msg.get("content")
        if isinstance(content, list):
            content = " ".join(c.get("text", "") for c in content if isinstance(c, dict))
        if isinstance(content, str) and content:
            out.append({"role": msg["role"], "content": content})
    return out[-keep:]


class _StreamCall:
    """A tool call assembled from stream deltas (mirrors the OpenAI tool-call shape)."""

    def __init__(self, call_id: str, name: str, args: str):
        self.id = call_id
        self.function = SimpleNamespace(name=name, arguments=args)

    def model_dump(self):
        return {"id": self.id, "type": "function",
                "function": {"name": self.function.name, "arguments": self.function.arguments}}


def _scan_stream(chunks):
    """Generator over llm.stream() chunks: yields {'type': 'delta', 'text': ...} events and
    collects tool-call deltas into a shared list. Returns (content, tool_calls) at the end."""
    content, slots = "", {}

    def harvested():
        calls = [_StreamCall(slot["id"] or f"stream_{i}", slot["name"], slot["args"] or "{}")
                 for i, slot in sorted(slots.items())]
        return content, calls

    for chunk in chunks:
        choice = chunk.choices[0] if getattr(chunk, "choices", None) else None
        delta = getattr(choice, "delta", None) if choice else None
        if delta is None:
            continue
        if getattr(delta, "content", None):
            content += delta.content
            yield {"type": "delta", "text": delta.content}
        for tc in getattr(delta, "tool_calls", None) or []:
            idx = tc.index if getattr(tc, "index", None) is not None else len(slots)
            slot = slots.setdefault(idx, {"id": "", "name": "", "args": ""})
            if getattr(tc, "id", None):
                slot["id"] = tc.id
            fn = getattr(tc, "function", None)
            if fn is not None:
                if getattr(fn, "name", None):
                    slot["name"] = fn.name
                if getattr(fn, "arguments", None):
                    slot["args"] += fn.arguments
    return harvested()


class Agent:
    def __init__(self, db: PartsDB, user_db: UserDB, kb: KnowledgeBase,
                 user_id: int | None = None, api_key: str | None = None,
                 has_credits: bool = False):
        self.db, self.user_db, self.kb = db, user_db, kb
        self.user_id = user_id  # scope facts/builds/tools to one account (None = legacy)
        self.api_key = api_key  # BYOK: the caller's own OpenRouter key (None = server key)
        # Free-tier accounts stay in the free pool; credited (and legacy/server)
        # accounts may use the curated cheap list and the paid fallbacks.
        self.use_credits = has_credits or user_id is None
        self.chain_mode = "credits" if has_credits else "free"
        self.allow_paid = has_credits or user_id is None
        self.last_budget: float | None = None
        self.schemas = tool_schemas(web_enabled=bool(settings.tavily_api_key))
        self.tools = make_tools(self, user_id)
        self.prompt_template = PROMPT_PATH.read_text(encoding="utf-8")

    @classmethod
    def from_env(cls) -> "Agent":
        return cls(PartsDB(ensure_parts_db()), UserDB(), KnowledgeBase())

    def system_prompt(self) -> str:
        facts = self.user_db.get_facts(self.user_id)
        fact_lines = "\n".join(f"- {k}: {v}" for k, v in facts.items() if v) or "- (none yet)"
        builds = "\n".join(self.user_db.recent_build_summaries(user_id=self.user_id)) \
            or "- (none yet)"
        schema = json.dumps(Build.model_json_schema(), separators=(",", ":"))
        return (self.prompt_template
                .replace("{profile_facts}", fact_lines)
                .replace("{recent_build_summaries}", builds)
                .replace("{build_json_schema}", schema))

    def quota_text(self) -> str:
        used = self.user_db.requests_today()
        return f"Model requests today (UTC): {used} / {settings.daily_request_budget}"

    def _call(self, tool_call) -> str:
        fn = self.tools.get(tool_call.function.name)
        if fn is None:
            return json.dumps({"error": f"Unknown tool: {tool_call.function.name}"})
        try:
            result = fn(**json.loads(tool_call.function.arguments or "{}"))
        except Exception as exc:  # every failure goes back to the model so it can self-correct
            result = {"error": f"{type(exc).__name__}: {exc}"}
        return json.dumps(result, default=str)[:8000]

    def _loop(self, messages: list[dict], steps: int, model=None) -> str:
        for _ in range(steps):
            msg = llm.chat(messages, tools=self.schemas, usage=self.user_db,
                           model=model, api_key=self.api_key, mode=self.chain_mode,
                           allow_paid=self.allow_paid).choices[0].message
            tool_calls, content = msg.tool_calls, msg.content or ""
            if not tool_calls:  # some free models write the call as text instead
                tool_calls, content = recover_tool_calls(content, self.schemas)
            if not tool_calls:
                messages.append({"role": "assistant", "content": content})
                return content
            messages.append({
                "role": "assistant",
                "content": content,
                "tool_calls": [tc.model_dump() for tc in tool_calls],
            })
            for tc in tool_calls:
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": self._call(tc)})
        final = llm.chat(
            messages + [{"role": "user", "content": "Give your final answer now."}],
            tools=self.schemas, tool_choice="none", usage=self.user_db, model=model,
            api_key=self.api_key, mode=self.chain_mode, allow_paid=self.allow_paid,
        ).choices[0].message
        return recover_tool_calls(final.content, self.schemas)[1]  # drop any call markup

    def _events(self, messages: list[dict], steps: int, model=None):
        """Streaming twin of _loop: yields {'type': 'delta'|'status', 'text': ...} events and
        ends with {'type': 'final', 'text': full_reply} (for stream_run, not the UI)."""
        for _ in range(steps):
            content, tool_calls = yield from _scan_stream(llm.stream(
                messages, tools=self.schemas, usage=self.user_db, model=model,
                api_key=self.api_key, mode=self.chain_mode,
                allow_paid=self.allow_paid))
            if not tool_calls:  # some free models write the call as text instead
                tool_calls, content = recover_tool_calls(content, self.schemas)
            if not tool_calls:
                messages.append({"role": "assistant", "content": content})
                yield {"type": "final", "text": content}
                return
            messages.append({
                "role": "assistant",
                "content": content,
                "tool_calls": [tc.model_dump() for tc in tool_calls],
            })
            for tc in tool_calls:
                yield {"type": "status", "text": f"Running {tc.function.name}…"}
                messages.append({"role": "tool", "tool_call_id": tc.id, "content": self._call(tc)})
        content, _ = yield from _scan_stream(llm.stream(
            messages + [{"role": "user", "content": "Give your final answer now."}],
            tools=self.schemas, tool_choice="none", usage=self.user_db, model=model,
            api_key=self.api_key, mode=self.chain_mode, allow_paid=self.allow_paid))
        content = recover_tool_calls(content, self.schemas)[1]  # drop any call markup
        messages.append({"role": "assistant", "content": content})
        yield {"type": "final", "text": content}

    def _check(self, text: str):
        build, error = extract_build(text)
        if error:
            return None, None, [error]
        if build is None:
            return None, None, []
        try:
            report = delta_v.evaluate(build, self.db)
        except (KeyError, ValueError, ZeroDivisionError) as exc:
            return build, None, [str(exc)]
        return build, report, delta_v.check_build(build, report, self.last_budget)

    def run(self, user_msg: str, history,
            model=None) -> tuple[str, Build | None, BuildReport | None]:
        self.last_budget = None
        messages = [
            {"role": "system", "content": self.system_prompt()},
            *_trim(history),
            {"role": "user", "content": user_msg},
        ]
        text = self._loop(messages, settings.max_agent_steps, model=model)
        build, report, problems = self._check(text)
        if problems:
            messages.append({"role": "user", "content": (
                "Automatic check of your build failed:\n- " + "\n- ".join(problems)
                + "\nFix the build and output the corrected ```json block."
            )})
            text2 = self._loop(messages, 2)
            build2, report2, problems2 = self._check(text2)
            if build2 is not None:
                text, build, report = text2, build2, report2
                if problems2:
                    text += "\n\n> Still flagged by the checker: " + "; ".join(problems2)
            else:
                text += "\n\n> Checker: " + "; ".join(problems)
        self.user_db.add_message("user", user_msg)
        self.user_db.add_message("assistant", text)
        return text, build, report

    def stream_run(self, user_msg: str, history, model=None):
        """Streaming turn: yields the same delta/status events _events() emits, then ends
        with {'type': 'result', 'value': (text, build, report)} — the definitive reply text
        (the UI replaces its accumulated stream with it, since the checker may append notes)."""
        self.last_budget = None
        messages = [
            {"role": "system", "content": self.system_prompt()},
            *_trim(history),
            {"role": "user", "content": user_msg},
        ]
        reply = ""
        try:
            for ev in self._events(messages, settings.max_agent_steps, model=model):
                if ev["type"] == "final":
                    reply = ev["text"]
                    continue
                yield ev
            build, report, problems = self._check(reply)
            if problems:
                yield {"type": "status", "text": "Checking the build…"}
                messages.append({"role": "user", "content": (
                    "Automatic check of your build failed:\n- " + "\n- ".join(problems)
                    + "\nFix the build and output the corrected ```json block."
                )})
                for ev in self._events(messages, 2, model=model):
                    if ev["type"] == "final":
                        reply = ev["text"]
                        continue
                    yield ev
                build2, report2, problems2 = self._check(reply)
                if build2 is not None:
                    build, report = build2, report2
                    if problems2:
                        reply += "\n\n> Still flagged by the checker: " + "; ".join(problems2)
                else:
                    reply += "\n\n> Checker: " + "; ".join(problems)
        except Exception as exc:  # a broken turn must still end with a result event
            yield {"type": "result", "value": (f"Something went wrong: {exc}", None, None)}
            return
        self.user_db.add_message("user", user_msg)
        self.user_db.add_message("assistant", reply)
        yield {"type": "result", "value": (reply, build, report)}

    def save_current(self, state, name=None) -> int | None:
        if not state:
            return None
        build = Build.model_validate(state["build"])
        report = BuildReport.model_validate(state["report"]) if state.get("report") else None
        return self.user_db.save_build(build, report, name)
