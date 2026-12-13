# Voxam system architecture

React runs in the browser. A single Uvicorn process serves the compiled frontend and the FastAPI routes on the same origin. PostgreSQL holds structured records, including the exam clock and worker progress. A private directory stores uploaded files, extracted text and audio.

```mermaid
flowchart LR
    Browser["React browser UI"]
    GitHub["GitHub API and archive host"]
    Groq["Groq"]
    Sarvam["Sarvam speech services"]

    subgraph App["Voxam process in the app container"]
        Static["Vite build and frontend routes"]
        API["FastAPI routes"]
        Session["Server-side sessions, BCrypt and CSRF"]
        Domains["Identity, classes, materials, exams and review"]
        Workers["Materials, exam and clock workers"]
        Extractor["Bubblewrap · Python, Poppler and Tesseract"]
        SQL["SQLAlchemy Core and Psycopg"]
    end

    DB[("PostgreSQL")]
    Data[("Private files on /data")]
    Browser -->|Same origin| Static
    Browser -->|REST and audio| API
    API --> Session --> Domains
    Domains --> SQL
    Workers --> SQL --> DB
    Domains --> Data
    Workers --> Extractor --> Data
    Workers --> GitHub
    Workers --> Groq
    Workers --> Sarvam
    Workers --> Data
```

The material worker claims PostgreSQL jobs using row locks. The exam worker invokes providers outside the attempt transaction, then checks the persisted turn and stage again before saving the result. The clock worker locks attempts and advances timing independently of provider and extraction calls.

See the [architecture decisions](adr/0004-fastapi.md) for implementation and operational details.
