# AI Interview Coach

A Python and FastAPI application for resume-aware interview practice. Candidates upload a PDF resume, review extracted profile details, complete a text interview, and receive a scored practice report.

## Features

- Candidate and target-role collection
- Secure PDF upload and text extraction
- Groq-backed resume profile, question, and answer analysis
- Reviewable and editable candidate profile
- Text interview chat with persisted questions and answers
- Deterministic, versioned rubric scoring
- Strengths, improvements, recommended topics, and report disclaimer
- Session history and deletion
- Video mode explicitly disabled unless Beyond Presence is configured

## Setup

1. Create and activate a virtual environment.
2. Install dependencies:

   ```powershell
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and add a Groq API key.
4. Start the application:

   ```powershell
   uvicorn app.main:app --reload
   ```

5. Open `http://127.0.0.1:8000`.

API documentation is available at `http://127.0.0.1:8000/docs`.

## Tests

```powershell
pytest -q
```

## Data and privacy

This MVP uses SQLite and stores private resume uploads in `uploads/`. Resume text and answers remain in the configured database. Use the delete-session action to remove an interview and its private resume file. The current demo does not collect accounts or log API keys, resume text, or answer content.
