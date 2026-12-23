"""Stage 7 & 5 Web App: Approval Dashboard (/) and Grounded Demo Chatbot (/demo/<slug>)."""

from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from pitch_agent.config import PROJECT_ROOT, Settings, get_settings
from pitch_agent.demo_chat import answer_demo_question
from pitch_agent.llm import LLMClient
from pitch_agent.outreach import count_words
from pitch_agent.pipeline import run_pitch_pipeline
from pitch_agent.store import PitchStore
from pitch_agent.tracker import SheetsTracker, create_tracker

templates = Jinja2Templates(directory=str(PROJECT_ROOT / "templates"))


class ChatBody(BaseModel):
    question: str


def create_app(
    settings: Optional[Settings] = None,
    store: Optional[PitchStore] = None,
    tracker: Optional[SheetsTracker] = None,
    llm: Optional[LLMClient] = None,
    allow_local_for_tests: bool = False,
) -> FastAPI:
    cfg = settings or get_settings()
    pitch_store = store or PitchStore(cfg.db_file)
    pitch_tracker = tracker or create_tracker(cfg)
    llm_client = llm if llm is not None else (LLMClient(cfg) if LLMClient(cfg).is_configured else None)

    app = FastAPI(title="Agentic Stack — Website-to-Pitch Agent")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "model": cfg.llm_model, "tracker": type(pitch_tracker).__name__}

    @app.get("/", response_class=HTMLResponse)
    def dashboard(request: Request, error: Optional[str] = None, selected: Optional[str] = None):
        pitches = pitch_store.list_all()
        active = pitch_store.get_by_slug(selected) if selected else (pitches[0] if pitches else None)
        return templates.TemplateResponse(
            request=request,
            name="dashboard.html",
            context={"pitches": pitches, "active": active, "error": error},
        )

    @app.post("/pitches/run")
    def run_pitch_form(url: str = Form(...), niche: str = Form(...)):
        outcome = run_pitch_pipeline(
            url=url,
            niche=niche,
            settings=cfg,
            store=pitch_store,
            tracker=pitch_tracker,
            llm=llm_client,
            allow_local_for_tests=allow_local_for_tests,
        )
        if not outcome.ok or not outcome.record:
            return RedirectResponse(url=f"/?error={outcome.error}", status_code=303)
        return RedirectResponse(url=f"/?selected={outcome.record.slug}", status_code=303)

    @app.post("/pitches/{pitch_id}/action")
    def pitch_action(
        pitch_id: str,
        action: str = Form(...),
        email_subject: Optional[str] = Form(default=None),
        email_body: Optional[str] = Form(default=None),
        linkedin_message: Optional[str] = Form(default=None),
        reply_status: Optional[str] = Form(default=None),
    ):
        rec = pitch_store.get_by_id(pitch_id)
        if not rec:
            raise HTTPException(status_code=404, detail="Pitch not found")

        if action == "approve":
            rec.status = "approved"
        elif action == "reject":
            rec.status = "rejected"
        elif action == "edit":
            if email_subject is not None:
                rec.outreach.email_subject = email_subject.strip()
            if email_body is not None:
                rec.outreach.email_body = email_body.strip()
            if linkedin_message is not None:
                rec.outreach.linkedin_message = linkedin_message.strip()
                rec.outreach.linkedin_word_count = count_words(rec.outreach.linkedin_message)
            rec.status = "edited"
        if reply_status in ("none", "replied", "booked", "not_interested"):
            rec.reply_status = reply_status  # type: ignore[assignment]

        # Human approval only — NEVER sends messages automatically!
        pitch_store.save(rec)
        pitch_tracker.upsert_pitch(rec)
        return RedirectResponse(url=f"/?selected={rec.slug}", status_code=303)

    @app.get("/demo/{slug}", response_class=HTMLResponse)
    def demo_page(request: Request, slug: str):
        rec = pitch_store.get_by_slug(slug)
        if not rec:
            raise HTTPException(status_code=404, detail="Demo not found")
        resp = templates.TemplateResponse(
            request=request,
            name="demo_chat.html",
            context={"pitch": rec},
        )
        resp.headers["X-Robots-Tag"] = "noindex, nofollow, noarchive"
        return resp

    @app.post("/api/demo/{slug}/chat")
    def demo_chat_api(slug: str, body: ChatBody):
        rec = pitch_store.get_by_slug(slug)
        if not rec:
            raise HTTPException(status_code=404, detail="Demo not found")
        ans = answer_demo_question(rec.knowledge, body.question, llm=llm_client)
        return JSONResponse(
            content={"answered": ans.answered, "reply": ans.reply, "source_url": ans.source_url},
            headers={"X-Robots-Tag": "noindex, nofollow"},
        )

    return app


app = create_app()
