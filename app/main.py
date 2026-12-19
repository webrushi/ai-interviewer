import logging
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from livekit import api as livekit_api

from app.config import (
    BASE_DIR,
    GROQ_API_KEY,
    INTERVIEW_QUESTION_COUNT,
    MAX_RESUME_SIZE_MB,
    LIVEKIT_URL,
    LIVEKIT_API_KEY,
    LIVEKIT_API_SECRET,
)
from app.database import Base, engine, get_db
from app.avatar import get_avatar_availability
from app.models import (
    Answer,
    CandidateProfile,
    Evaluation,
    Interview,
    Question,
    Report,
    Resume,
)
from app.schemas import (
    AnswerRequest,
    CandidateProfileResponse,
    CandidateProfileUpdate,
    CreateInterviewRequest,
    ModeRequest,
)
from app.services import (
    analyze_resume,
    calculate_overall_score,
    evaluate_answer,
    extract_pdf_text,
    generate_questions,
    validate_pdf_header,
)


logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("ai-interview")

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="AI Interview Coach",
    description="A resume-aware practice interview platform",
    version="1.0.0",
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

app.mount("/static", StaticFiles(directory=BASE_DIR / "app" / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "app" / "templates")


@app.middleware("http")
async def request_context(request: Request, call_next):
    request_id = str(uuid.uuid4())
    try:
        response = await call_next(request)
    except Exception as exc:
        logger.exception("request_failed request_id=%s path=%s", request_id, request.url.path)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred.", "request_id": request_id},
        )
    response.headers["X-Request-ID"] = request_id
    return response


def get_interview(db: Session, interview_id: str) -> Interview:
    interview = db.get(Interview, interview_id)
    if not interview:
        raise HTTPException(status_code=404, detail="Interview not found.")
    return interview


@app.get("/", response_class=HTMLResponse)
def landing(request: Request):
    return templates.TemplateResponse("landing.html", {"request": request})


@app.get("/interview/{interview_id}", response_class=HTMLResponse)
def interview_page(request: Request, interview_id: str):
    return templates.TemplateResponse(
        "interview.html",
        {"request": request, "interview_id": interview_id},
    )


@app.get("/api/v1/health")
def health():
    avatar = get_avatar_availability()
    return {
        "status": "ok",
        "groq_configured": bool(GROQ_API_KEY) and not GROQ_API_KEY.startswith("replace"),
        "avatar_available": avatar.available,
    }


@app.get("/api/v1/sessions")
def list_sessions(db: Session = Depends(get_db)):
    interviews = db.query(Interview).order_by(Interview.created_at.desc()).limit(30).all()
    return [
        {
            "id": interview.id,
            "candidate_name": interview.candidate_name,
            "target_role": interview.target_role,
            "mode": interview.mode,
            "status": interview.status,
            "created_at": interview.created_at,
        }
        for interview in interviews
    ]


@app.post("/api/v1/interviews", status_code=201)
def create_interview(payload: CreateInterviewRequest, db: Session = Depends(get_db)):
    interview = Interview(
        candidate_name=payload.candidate_name,
        target_role=payload.target_role,
        status="created",
    )
    db.add(interview)
    db.commit()
    db.refresh(interview)
    return {"id": interview.id, "candidate_name": interview.candidate_name, "target_role": interview.target_role}


@app.post("/api/v1/interviews/{interview_id}/resume")
async def upload_resume(
    interview_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    interview = get_interview(db, interview_id)
    filename = file.filename or ""
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    upload_dir = BASE_DIR / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    storage_key = f"{uuid.uuid4()}.pdf"
    path = upload_dir / storage_key

    size = 0
    with path.open("wb") as output:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_RESUME_SIZE_MB * 1024 * 1024:
                path.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=413,
                    detail=f"Resume exceeds the {MAX_RESUME_SIZE_MB} MB limit.",
                )
            output.write(chunk)
    if size == 0:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="The uploaded PDF is empty.")

    try:
        validate_pdf_header(path)
        extracted_text = extract_pdf_text(path)
    except (ValueError, RuntimeError) as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="The PDF could not be processed.") from exc

    interview.status = "resume_processing"
    resume = Resume(
        interview_id=interview.id,
        original_filename=filename,
        mime_type="application/pdf",
        file_size=size,
        storage_key=storage_key,
        extracted_text=extracted_text,
        processing_status="processing",
    )
    db.add(resume)
    db.commit()

    try:
        profile = await analyze_resume(extracted_text, interview.target_role)
    except Exception as exc:
        resume.processing_status = "failed"
        interview.status = "failed"
        db.commit()
        raise HTTPException(status_code=502, detail="Resume analysis failed. Please retry.") from exc

    candidate_profile = CandidateProfile(
        interview_id=interview.id,
        skills=profile.skills,
        projects=profile.projects,
        education=profile.education,
        experience=profile.experience,
        certifications=profile.certifications,
        tools=profile.tools,
        discussion_topics=profile.discussion_topics,
        uncertainties=profile.uncertainties,
        confirmed_by_candidate=False,
    )
    resume.processing_status = "completed"
    interview.status = "ready"
    db.add(candidate_profile)
    db.commit()
    db.refresh(candidate_profile)
    return CandidateProfileResponse(
        skills=candidate_profile.skills,
        projects=candidate_profile.projects,
        education=candidate_profile.education,
        experience=candidate_profile.experience,
        certifications=candidate_profile.certifications,
        tools=candidate_profile.tools,
        discussion_topics=candidate_profile.discussion_topics,
        uncertainties=candidate_profile.uncertainties,
        confirmed_by_candidate=candidate_profile.confirmed_by_candidate,
    )


@app.get("/api/v1/interviews/{interview_id}/profile")
def get_profile(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)
    profile = interview.profile
    if not profile:
        raise HTTPException(status_code=404, detail="Resume profile is not ready.")
    return CandidateProfileResponse(
        skills=profile.skills,
        projects=profile.projects,
        education=profile.education,
        experience=profile.experience,
        certifications=profile.certifications,
        tools=profile.tools,
        discussion_topics=profile.discussion_topics,
        uncertainties=profile.uncertainties,
        confirmed_by_candidate=profile.confirmed_by_candidate,
    )


@app.patch("/api/v1/interviews/{interview_id}/profile")
def update_profile(
    interview_id: str,
    payload: CandidateProfileUpdate,
    db: Session = Depends(get_db),
):
    interview = get_interview(db, interview_id)
    profile = interview.profile
    if not profile:
        raise HTTPException(status_code=404, detail="Resume profile is not ready.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        if field != "confirmed_by_candidate":
            setattr(profile, field, value)
    profile.confirmed_by_candidate = payload.confirmed_by_candidate
    db.commit()
    db.refresh(profile)
    return {"confirmed_by_candidate": profile.confirmed_by_candidate}


@app.post("/api/v1/interviews/{interview_id}/mode")
def select_mode(
    interview_id: str,
    payload: ModeRequest,
    db: Session = Depends(get_db),
):
    interview = get_interview(db, interview_id)
    if payload.mode == "video":
        avatar = get_avatar_availability()
        if not avatar.available:
            raise HTTPException(
                status_code=409,
                detail=avatar.message,
            )
    interview.mode = payload.mode
    db.commit()
    return {"mode": interview.mode}


@app.post("/api/v1/interviews/{interview_id}/start")
async def start_interview(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)
    if not interview.profile or not interview.profile.confirmed_by_candidate:
        raise HTTPException(status_code=409, detail="Confirm the resume profile before starting.")
    if interview.mode not in {"text", "video"}:
        raise HTTPException(status_code=409, detail="Select an interview mode first.")
    if interview.questions:
        return {"current_question": interview.questions[0].question_text, "question_id": interview.questions[0].id}

    profile = {
        "skills": interview.profile.skills,
        "projects": interview.profile.projects,
        "education": interview.profile.education,
        "experience": interview.profile.experience,
        "tools": interview.profile.tools,
        "discussion_topics": interview.profile.discussion_topics,
    }
    generated = await generate_questions(profile, interview.target_role, INTERVIEW_QUESTION_COUNT)
    for index, item in enumerate(generated, start=1):
        db.add(Question(
            interview_id=interview.id,
            sequence_number=index,
            question_text=item["question_text"],
            question_type=item["question_type"],
            difficulty=item["difficulty"],
        ))
    interview.status = "in_progress"
    db.commit()
    first = db.query(Question).filter_by(interview_id=interview.id).order_by(Question.sequence_number).first()
    return {"current_question": first.question_text, "question_id": first.id, "sequence": 1}

@app.post("/api/v1/interviews/{interview_id}/video-token")
def create_video_token(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)

    if interview.mode != "video":
        raise HTTPException(
            status_code=409,
            detail="Select video interview mode first."
        )

    if not interview.profile or not interview.profile.confirmed_by_candidate:
        raise HTTPException(
            status_code=409,
            detail="Confirm your resume profile before starting."
        )

    if not all([LIVEKIT_URL, LIVEKIT_API_KEY, LIVEKIT_API_SECRET]):
        raise HTTPException(
            status_code=503,
            detail="LiveKit is not configured correctly."
        )

    room_name = f"interview-{interview.id}"
    identity = f"candidate-{interview.id}"

    token = (
        livekit_api.AccessToken(LIVEKIT_API_KEY, LIVEKIT_API_SECRET)
        .with_identity(identity)
        .with_name(interview.candidate_name)
        .with_grants(
            livekit_api.VideoGrants(
                room_join=True,
                room=room_name,
                can_publish=True,
                can_subscribe=True,
            )
        )
        .with_room_config(
            livekit_api.RoomConfiguration(
                agents=[
                    livekit_api.RoomAgentDispatch(
                        agent_name="ai-interviewer",
                        metadata=interview.id,
                    )
                ]
            )
        )
        .to_jwt()
    )

    return {
        "server_url": LIVEKIT_URL,
        "room_name": room_name,
        "participant_token": token,
    }


@app.get("/api/v1/interviews/{interview_id}/current-question")
def current_question(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)
    for question in sorted(interview.questions, key=lambda item: item.sequence_number):
        if not question.answers:
            return {
                "id": question.id,
                "question_text": question.question_text,
                "question_type": question.question_type,
                "sequence_number": question.sequence_number,
            }
    raise HTTPException(status_code=409, detail="There are no unanswered questions.")


@app.post("/api/v1/interviews/{interview_id}/answers")
async def submit_answer(
    interview_id: str,
    payload: AnswerRequest,
    db: Session = Depends(get_db),
):
    interview = get_interview(db, interview_id)
    question = db.get(Question, payload.question_id)
    if not question or question.interview_id != interview.id:
        raise HTTPException(status_code=404, detail="Question not found for this interview.")
    if question.answers:
        raise HTTPException(status_code=409, detail="This answer has already been submitted.")

    answer = Answer(
        question_id=question.id,
        interview_id=interview.id,
        answer_text=payload.answer_text,
    )
    db.add(answer)
    db.flush()
    result = await evaluate_answer(
        question.question_text,
        question.question_type,
        payload.answer_text,
        interview.target_role,
    )
    evaluation = Evaluation(
        answer_id=answer.id,
        criterion_scores=result["criterion_scores"],
        evidence=result["evidence"],
        strengths=result["strengths"],
        improvements=result["improvements"],
        confidence=result["confidence"],
    )
    db.add(evaluation)
    db.commit()
    return {"answer_id": answer.id, "evaluation": result}


@app.post("/api/v1/interviews/{interview_id}/next-question")
def next_question(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)
    ordered = sorted(interview.questions, key=lambda item: item.sequence_number)
    for question in ordered:
        if not question.answers:
            return {
                "id": question.id,
                "question_text": question.question_text,
                "sequence_number": question.sequence_number,
            }
    return {"complete": True}


@app.post("/api/v1/interviews/{interview_id}/complete")
def complete_interview(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)
    if interview.status == "completed" and interview.report:
        return {"complete": True, "report_id": interview.report.id}
    ordered = sorted(interview.questions, key=lambda item: item.sequence_number)
    unanswered = [question for question in ordered if not question.answers]
    if unanswered and len(interview.answers) > 0:
        interview.status = "completed"
    elif not ordered:
        raise HTTPException(status_code=409, detail="Start the interview before completing it.")
    else:
        interview.status = "completed"
    interview.completed_at = datetime.now(timezone.utc)
    db.commit()
    return {"complete": True}


@app.post("/api/v1/interviews/{interview_id}/evaluate")
def evaluate_interview(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)
    if interview.report:
        return build_report_response(interview)
    if not interview.answers:
        raise HTTPException(status_code=409, detail="Submit at least one answer before evaluation.")

    totals = {name: [] for name in ("relevance", "technical_knowledge", "clarity", "depth", "problem_solving")}
    strengths = []
    improvements = []
    for answer in sorted(interview.answers, key=lambda item: item.submitted_at):
        if not answer.evaluations:
            continue
        evaluation = answer.evaluations[0]
        for name in totals:
            totals[name].append(evaluation.criterion_scores.get(name, 0))
        strengths.extend(evaluation.strengths)
        improvements.extend(evaluation.improvements)

    category_scores = {
        name: round(sum(scores) / len(scores) * 20) if scores else 0
        for name, scores in totals.items()
    }
    criterion_means = {
        name: round(sum(scores) / len(scores), 2) if scores else 0
        for name, scores in totals.items()
    }
    overall = calculate_overall_score({
        name: min(5, round(value))
        for name, value in criterion_means.items()
    })

    def unique(items: list[str], limit: int) -> list[str]:
        result = []
        for item in items:
            if item and item not in result:
                result.append(item)
            if len(result) >= limit:
                break
        return result

    recommended_topics = []
    for topic in (interview.profile.discussion_topics if interview.profile else []):
        recommended_topics.append(topic)
    if not recommended_topics:
        recommended_topics = ["Role fundamentals", "Project trade-offs", "Behavioral examples"]

    report = Report(
        interview_id=interview.id,
        overall_score=overall,
        category_scores=category_scores,
        summary=f"{interview.candidate_name}'s practice performance for the {interview.target_role} role.",
        strengths=unique(strengths, 5),
        improvements=unique(improvements, 5),
        recommended_topics=unique(recommended_topics, 5),
    )
    interview.status = "completed"
    interview.completed_at = datetime.now(timezone.utc)
    db.add(report)
    db.commit()
    db.refresh(interview)
    return build_report_response(interview)


def build_report_response(interview: Interview):
    report = interview.report
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    return {
        "interview_id": interview.id,
        "candidate_name": interview.candidate_name,
        "target_role": interview.target_role,
        "interview_date": interview.completed_at or interview.created_at,
        "mode": interview.mode,
        "overall_score": report.overall_score,
        "score_scale": "0-100",
        "rubric_version": interview.rubric_version,
        "category_scores": report.category_scores,
        "summary": report.summary,
        "strengths": report.strengths,
        "improvements": report.improvements,
        "recommended_topics": report.recommended_topics,
        "disclaimer": "This is AI-generated practice feedback, not a hiring decision.",
    }


@app.get("/api/v1/interviews/{interview_id}/report")
def get_report(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)
    return build_report_response(interview)


@app.delete("/api/v1/interviews/{interview_id}")
def delete_interview(interview_id: str, db: Session = Depends(get_db)):
    interview = get_interview(db, interview_id)
    if interview.resume:
        (BASE_DIR / "uploads" / interview.resume.storage_key).unlink(missing_ok=True)
    db.delete(interview)
    db.commit()
    return {"deleted": True}
