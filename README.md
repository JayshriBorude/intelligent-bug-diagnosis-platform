# Intelligent Bug Diagnosis Platform with Fix Recommendation Assistance

## Project Overview

The Intelligent Bug Diagnosis Platform is an AI-powered application designed to help developers identify, analyze, and resolve software defects efficiently.

The platform uses Retrieval-Augmented Generation (RAG), semantic similarity, historical defect knowledge bases, and AI agents to analyze bug reports, identify possible root causes, detect duplicate bugs, and recommend potential fixes.

## Problem Statement

Software developers frequently spend significant time analyzing error logs, debugging code, identifying root causes, and searching for previously resolved issues.

This project aims to simplify the debugging process by providing an intelligent platform that analyzes bug reports and retrieves relevant historical solutions.

## Objectives

- Automate initial bug report analysis.
- Analyze stack traces and error logs.
- Identify similar historical defects.
- Detect duplicate bug reports.
- Identify possible root causes.
- Recommend potential fixes using AI.
- Build a searchable historical defect knowledge base.

## Key Features

1. Bug Report Submission
   - Direct text input.
   - Stack trace submission.
   - Error log submission.
   - File upload support.

2. Historical Defect Knowledge Base
   - Collect public bug datasets.
   - Clean and preprocess defect reports.
   - Generate text embeddings.
   - Store embeddings in a vector database.

3. Intelligent Bug Diagnosis
   - Bug classification.
   - Log analysis.
   - Root cause identification.
   - Duplicate bug detection.
   - Fix recommendations.

4. RAG-Based Retrieval
   - Retrieve similar historical bugs.
   - Provide relevant context to the language model.
   - Generate context-aware recommendations.

## AI Agent Responsibilities

- Triage Agent: Classifies bugs based on type and severity.
- Log Analysis Agent: Analyzes error logs and stack traces.
- Root Cause Agent: Identifies possible causes of software defects.
- Duplicate Detection Agent: Finds similar historical bug reports.
- Remediation Agent: Suggests possible solutions and fixes.

## Proposed Technology Stack

| Component | Technology |
|---|---|
| Frontend | React.js |
| Backend | Python, FastAPI |
| Database | MongoDB |
| LLM | Gemini API |
| Embeddings | Sentence Transformers |
| Vector Database | ChromaDB |
| RAG Framework | LangChain |
| Agent Orchestration | LangGraph |
| Data Processing | Pandas, NumPy |
| Version Control | Git, GitHub |

## System Workflow

1. Developer submits a bug report.
2. Backend receives and validates the report.
3. Bug details are processed.
4. Relevant historical defects are retrieved using semantic search.
5. RAG provides relevant context to the LLM.
6. AI agents analyze the submitted bug.
7. The platform generates structured findings and fix recommendations.
8. Results are displayed to the developer.

## Project Milestones

### Milestone 1: Foundation and Bug Understanding
- Research defect analysis workflows.
- Study RAG architecture and semantic similarity.
- Design system architecture.
- Define AI agent responsibilities.
- Develop the bug submission module.
- Design the historical defect knowledge base.

### Future Milestones
Further implementation and enhancements will be added according to the internship guidelines.

## Project Status

Currently in the Milestone 1 – Foundation and Bug Understanding phase.

## Repository Structure

```text
intelligent-bug-diagnosis-platform/
├── docs/
├── frontend/
├── backend/
├── data/
├── notebooks/
├── README.md
└── .gitignore
```

## Internship

Infosys Springboard Virtual Internship  
Batch: 2026–2027

**Project:** Creation of Intelligent Bug Diagnosis Platform with Fix Recommendation Assistance

## Setup and Installation

### Prerequisites

- Python 3.10+ (tested with 3.12.6)
- MongoDB (local instance or MongoDB Atlas) � required for persistent bug report storage
- Git

### Install dependencies

``bash
pip install -r backend/requirements.txt
``n
Dependencies: fastapi, uvicorn, pymongo, python-multipart, pydantic, python-dotenv, chromadb, sentence-transformers, torch.

### Configure MongoDB

1. Copy .env.example to backend/.env:
   ``bash
   cp .env.example backend/.env
   ``n2. Edit backend/.env and set your MongoDB connection string:
   ``n   MONGODB_URL=mongodb://localhost:27017
   ``n   or your MongoDB Atlas URI.

**Important:** backend/.env contains private credentials. It is listed in .gitignore and must never be committed to Git.

### Start the backend

From the project root:

``bash
python -m uvicorn backend.main:app --reload --reload-dir backend
``n
The backend starts at http://127.0.0.1:8000. The frontend dashboard is served at http://127.0.0.1:8000/. API docs (Swagger) are at http://127.0.0.1:8000/docs.

### Verify MongoDB connection

On startup, the console should print:

``nMongoDB connected successfully!
``n
If MongoDB is unavailable, a warning is printed:

``nWARNING: MongoDB not connected. Using in-memory storage (data will not persist across restarts).
``n
You can also verify via the API:

``bash
curl http://127.0.0.1:8000/bugs
``n
This should return previously stored bug reports.

### Database and collections

- **Database:** bug_diagnosis_db
- **Collections:** bug_reports, bug_contexts, triage_results, log_analysis_results, duplicate_detection_results, root_cause_results, remediation_results

### ChromaDB (historical knowledge base)

The historical defect knowledge base is stored in data/chroma_db/ (ChromaDB persistent collection historical_bug_reports, ~21,500 records). This directory is gitignored. Do not delete or rebuild it.
