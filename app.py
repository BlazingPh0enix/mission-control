"""Gradio entry point (Hugging Face Space, Render, or local)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

import gradio as gr  # noqa: E402

from kerbal_copilot import llm  # noqa: E402
from kerbal_copilot.models import Build, BuildReport  # noqa: E402
from kerbal_copilot.tools.diagram import render_state  # noqa: E402
from kerbal_copilot.ui import tables  # noqa: E402

try:  # ZeroGPU refuses to start without at least one @spaces.GPU function
    import spaces

    @spaces.GPU(duration=1)
    def _zerogpu_placeholder():
        return None
except ImportError:  # not on ZeroGPU (laptop, Render, your PC)
    pass

MISSIONS = [
    "low kerbin orbit",
    "mun flyby",
    "mun orbit",
    "mun landing and return",
    "minmus orbit",
    "minmus landing and return",
]
ROLES = ["", "engine", "tank", "command", "decoupler", "parachute", "power", "antenna",
         "science", "rcs", "docking", "heat_shield"]

# Column plans for the dataframes: percentages keep everything visible at any panel width.
STAGE_WIDTHS = ["24%", "19%", "19%", "19%", "19%"]
STAGE_TYPES = ["str", "number", "number", "number", "number"]
BUILD_WIDTHS = ["6%", "16%", "24%", "11%", "10%", "24%", "9%"]
BUILD_TYPES = ["number", "str", "str", "number", "str", "str", "str"]
PART_WIDTHS = ["15%", "25%", "15%", "5%", "10%", "12%", "10%", "8%"]
PART_TYPES = ["str", "str", "str", "str", "number", "number", "number", "str"]
MOD_WIDTHS = ["34%", "22%", "26%", "18%"]
MOD_TYPES = ["str", "str", "str", "str"]


def build_app(agent) -> gr.Blocks:
    def respond(message, history, state, model):
        """Streamed turn: chat text and tool status arrive live, the side panel
        (diagram, summary, stage table) updates when the result is complete."""
        message = (message or "").strip()
        if not message:
            yield (gr.update(), "", state, "", gr.update(), gr.update(), gr.update(),
                   agent.quota_text())
            return
        base = history or []
        history = base + [{"role": "user", "content": message},
                          {"role": "assistant", "content": ""}]
        pinned = model if model and model != "auto" else None
        yield (history, "", state, "⏳ Thinking…", gr.update(), gr.update(), gr.update(),
               agent.quota_text())
        fresh = True  # the next delta starts a new tool round: replace, don't append
        try:
            for ev in agent.stream_run(message, base, model=pinned):
                kind = ev["type"]
                if kind == "delta":
                    text = ev["text"]
                    history[-1]["content"] = (text if fresh
                                              else (history[-1]["content"] or "") + text)
                    fresh = False
                    yield (history, "", state, "", gr.update(), gr.update(), gr.update(),
                           agent.quota_text())
                elif kind == "status":
                    fresh = True  # a tool ran: the following text is a new answer round
                    yield (history, "", state, f"🛠️ {ev['text']}", gr.update(), gr.update(),
                           gr.update(), agent.quota_text())
                elif kind == "result":
                    text, build, report = ev["value"]
                    if build is not None:
                        state = {"build": build.model_dump(),
                                 "report": report.model_dump() if report else None}
                    history[-1]["content"] = text
                    yield (history, "", state, "", render_state(state, agent.db),
                           tables.summary_md(state), tables.stage_rows(state),
                           agent.quota_text())
        except Exception as exc:  # show the problem in the chat instead of a red error toast
            history[-1]["content"] = f"Something went wrong: {exc}"
            yield (history, "", state, "", gr.update(), gr.update(), gr.update(),
                   agent.quota_text())

    def save_build(state, name):
        if not state:
            return "Nothing to save yet.", gr.update()
        build = Build.model_validate(state["build"])
        report = BuildReport.model_validate(state["report"]) if state.get("report") else None
        build_id = agent.user_db.save_build(build, report, (name or "").strip() or None)
        return f"Saved as build #{build_id}.", tables.build_rows(agent.user_db.list_builds())

    def load_build(build_id):
        if build_id is None:
            return None, "<p>Enter a build id from the table first.</p>", "", []
        try:
            build, report = agent.user_db.load_build(int(build_id))
        except (KeyError, ValueError) as exc:
            return None, f"<p>{exc}</p>", "", []
        state = {"build": build.model_dump(), "report": report.model_dump() if report else None}
        return (state, render_state(state, agent.db), tables.summary_md(state),
                tables.stage_rows(state))

    def save_outcome(build_id, flight_status, outcome):
        if build_id is not None:
            agent.user_db.set_outcome(int(build_id), flight_status, outcome or "")
        return tables.build_rows(agent.user_db.list_builds())

    def save_profile(game_mode, unlocked, prefs):
        agent.user_db.set_fact("game_mode", game_mode or "")
        agent.user_db.set_fact("unlocked_tech", unlocked or "")
        agent.user_db.set_fact("preferences", prefs or "")
        return "Profile saved."

    def search_parts(query, role):
        return tables.part_rows(agent.db.search(query or "", role=role or None, limit=25))

    facts = agent.user_db.get_facts()
    model_choices = [("Auto (default chain)", "auto")] + llm.model_options(40)

    with gr.Blocks(title="Kerbal Copilot") as demo:
        state = gr.State(None)
        with gr.Row(elem_id="topbar", equal_height=False):
            gr.Markdown("# 🚀 Kerbal Copilot\n"
                        "Design rockets that fit your tech tree, mods and delta-v budget.",
                        elem_id="header")
            model_dd = gr.Dropdown(model_choices, value="auto", label="Model",
                                   filterable=True, min_width=420, elem_id="model")
        with gr.Row(equal_height=False):
            with gr.Column(scale=5, min_width=560):
                chat = gr.Chatbot(
                    height=600, show_label=False, elem_id="chat",
                    placeholder="Describe a mission — the copilot picks parts from your "
                                "install, stages them and checks the delta-v for you.")
                note = gr.Markdown("", elem_id="note")
                with gr.Row():
                    box = gr.Textbox(placeholder="Design a Mun lander for career mode with "
                                                 "mid-tier tech", show_label=False,
                                     container=False, scale=6, elem_id="composer")
                    send = gr.Button("Send", variant="primary", scale=1, min_width=100)
                with gr.Row():
                    mission = gr.Dropdown(MISSIONS, label="Quick start: pick a mission",
                                          value=None, scale=3)
                    quota = gr.Markdown(agent.quota_text(), elem_id="quota", scale=1)
            with gr.Column(scale=4, min_width=540, elem_id="side"):
                with gr.Tab("Current build"):
                    diagram = gr.HTML()
                    summary = gr.Markdown()
                    stages = gr.Dataframe(headers=tables.STAGE_HEADERS, interactive=False,
                                          datatype=STAGE_TYPES, column_widths=STAGE_WIDTHS,
                                          wrap=True, max_height=260)
                    with gr.Row():
                        build_name = gr.Textbox(label="Save as", scale=3)
                        save_btn = gr.Button("Save build", scale=1)
                    save_msg = gr.Markdown()
                with gr.Tab("Saved builds"):
                    saved = gr.Dataframe(headers=tables.BUILD_HEADERS, interactive=False,
                                         datatype=BUILD_TYPES, column_widths=BUILD_WIDTHS,
                                         wrap=True, max_height=300,
                                         value=tables.build_rows(agent.user_db.list_builds()))
                    with gr.Row():
                        build_id = gr.Number(label="Build id", precision=0)
                        flight_status = gr.Dropdown(["draft", "flown", "retired"],
                                                    value="flown", label="Status")
                    outcome = gr.Textbox(label="Outcome notes",
                                         placeholder="Reached Mun orbit with 150 m/s spare")
                    with gr.Row():
                        load_btn = gr.Button("Load into viewer")
                        outcome_btn = gr.Button("Save outcome")
                with gr.Tab("Parts"):
                    with gr.Row():
                        part_q = gr.Textbox(label="Search parts", scale=4,
                                            placeholder="2.5m vacuum engine")
                        part_role = gr.Dropdown(ROLES, value="", label="Role", scale=2)
                    part_results = gr.Dataframe(headers=tables.PART_HEADERS, interactive=False,
                                                datatype=PART_TYPES, column_widths=PART_WIDTHS,
                                                wrap=True, max_height=440)
                with gr.Tab("Mods"):
                    gr.Dataframe(headers=tables.MOD_HEADERS, interactive=False,
                                 datatype=MOD_TYPES, column_widths=MOD_WIDTHS, wrap=True,
                                 max_height=440, value=tables.mod_rows(agent.db.mods()))
                with gr.Tab("Profile"):
                    game_mode = gr.Dropdown(["career", "science", "sandbox"],
                                            value=facts.get("game_mode") or "career",
                                            label="Game mode")
                    unlocked = gr.Textbox(value=facts.get("unlocked_tech", ""),
                                          label="Unlocked tech node ids (comma-separated)")
                    prefs = gr.Textbox(value=facts.get("preferences", ""), label="Preferences",
                                       lines=3)
                    profile_btn = gr.Button("Save profile")
                    profile_msg = gr.Markdown()

        outputs = [chat, box, state, note, diagram, summary, stages, quota]
        box.submit(respond, [box, chat, state, model_dd], outputs, api_name="chat")
        send.click(respond, [box, chat, state, model_dd], outputs)
        mission.change(lambda m: f"Design a rocket for: {m}." if m else "", mission, box)
        save_btn.click(save_build, [state, build_name], [save_msg, saved])
        load_btn.click(load_build, build_id, [state, diagram, summary, stages])
        outcome_btn.click(save_outcome, [build_id, flight_status, outcome], saved)
        part_q.submit(search_parts, [part_q, part_role], part_results)
        profile_btn.click(save_profile, [game_mode, unlocked, prefs], [profile_msg])
    return demo


def error_app(message: str) -> gr.Blocks:
    """Shown instead of the real UI when startup fails, so the Space explains itself."""
    with gr.Blocks(title="Kerbal Copilot") as demo:
        gr.Markdown(f"## Kerbal Copilot couldn't start\n\n{message}\n\n"
                    "Check the Space secrets (HF_TOKEN, HF_DATA_REPO) and the logs.")
    return demo


def create_demo() -> gr.Blocks:
    from kerbal_copilot.agent import Agent

    try:
        agent = Agent.from_env()
    except Exception as exc:
        return error_app(str(exc))
    return build_app(agent)


def _full_app():
    """The FastAPI app (REST + SSE + SPA) with the legacy gradio UI at /gradio.

    Aliases this module as "app" first so backend.api's
    "from app import create_demo" reuses this instance instead of re-importing
    (which would build a second demo and double the startup work).
    """
    sys.modules.setdefault("app", sys.modules[__name__])
    from backend.api import app as full  # builds create_api() once

    return full


_ON_SPACE = bool(os.getenv("SPACE_ID"))  # set on Hugging Face Spaces

# Locally `app` stays None and __main__ runs uvicorn directly.
app = None


if __name__ == "__main__":
    import socket
    import time

    import uvicorn

    port = int(os.getenv("GRADIO_SERVER_PORT") or os.getenv("PORT") or 7860)

    def _port_free(p: int) -> bool:
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", p)) != 0

    if _ON_SPACE:
        # The gradio SDK supervisor expects a gradio launch — so give it one that
        # serves our API: _full_app() builds a gradio routes.App (KC_SPACE_SERVED_
        # BY_GRADIO=1) carrying every /api route, and launch() appends gradio's
        # own routes (pointer page at /, /gradio_api/*) on top. SSR off: plain
        # uvicorn binds :7860 and SSE streams straight through.
        os.environ.setdefault("KC_SPACE_SERVED_BY_GRADIO", "1")
        import gradio as gr

        pointer = gr.Blocks(title="Kerbal Copilot")
        with pointer:
            gr.Markdown(
                "# 🚀 Kerbal Copilot API\n\nThe app lives at "
                "[kerbal-copilot.netlify.app](https://kerbal-copilot.netlify.app) "
                "— this Space serves its `/api` backend. Sign up there, connect "
                "your OpenRouter key (BYOK), and design rockets.")
        try:
            pointer.launch(_app=_full_app(), ssr_mode=False,
                           server_name="0.0.0.0", server_port=port, quiet=True)
        except OSError as exc:  # the port raced by the supervisor's stack
            print(f"launch failed ({exc}) — idling so the Space stays up",
                  file=sys.stderr)
            while True:
                time.sleep(3600)
    else:
        waited = 0
        while waited < 180 and not _port_free(port):
            print(f"port {port} busy — retrying in 15 s", file=sys.stderr)
            time.sleep(15)
            waited += 15
        if _port_free(port):
            uvicorn.run(_full_app(), host="0.0.0.0", port=port)
        else:
            print(f"port {port} still busy after 3 min — idling", file=sys.stderr)
            while True:
                time.sleep(3600)


if __name__ == "__main__":
    import socket
    import time

    import httpx
    import uvicorn

    # The Space supervisor tells the app which port to bind (GRADIO_SERVER_PORT,
    # then PORT); 7860 is only the default outside HF.
    port = int(os.getenv("GRADIO_SERVER_PORT") or os.getenv("PORT") or 7860)

    if _ON_SPACE:
        interesting = {k: v for k, v in os.environ.items()
                       if any(t in k for t in ("PORT", "GRADIO", "SPACE", "HOST"))}
        print("PORT env:", interesting, file=sys.stderr)

    def _port_free(p: int) -> bool:
        with socket.socket() as s:
            return s.connect_ex(("127.0.0.1", p)) != 0

    def _probe(p: int) -> None:
        """Log what is already listening on the port (diagnostics to stderr)."""
        try:
            r = httpx.get(f"http://127.0.0.1:{p}/", timeout=5)
            title = r.text[r.text.find("<title>") + 7:r.text.find("</title>")] \
                if "<title>" in r.text else r.text[:60]
            print(f"port {p} busy: {r.status_code} "
                  f"server={r.headers.get('server')} "
                  f"x-powered-by={r.headers.get('x-powered-by')} "
                  f"title={title!r}", file=sys.stderr)
        except Exception as exc:  # not HTTP (or refused) — just say so
            print(f"port {p} busy, not HTTP ({exc})", file=sys.stderr)

    # Never exit non-zero: uvicorn sys.exit(1)s on a bind error and HF would
    # mark the Space RUNTIME_ERROR. Wait for the port, then bind or idle.
    waited = 0
    while waited < 180 and not _port_free(port):
        if waited % 60 == 0:
            _probe(port)
        time.sleep(15)
        waited += 15
    if _port_free(port):
        uvicorn.run(app if app is not None else _full_app(),
                    host="0.0.0.0", port=port)
    else:
        print(f"port {port} still busy after 3 min — idling so the Space "
              "does not flip to error", file=sys.stderr)
        while True:
            time.sleep(3600)
