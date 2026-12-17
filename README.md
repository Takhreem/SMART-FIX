# SMART FIX — Civic Issue Reporting System

SMART FIX is a Flask-based civic issue reporting application that helps people report local problems such as potholes, garbage accumulation, and water leakage, and supports issue tracking and management.

## Features
- Civic issue reporting and tracking
- User, worker, and administrator dashboards
- Issue assignment and status management
- Location and community-oriented reporting

## Tech Stack
- Python and Flask
- HTML, CSS, JavaScript
- SQLite for local development
- Gemini API integration configured through an environment variable

## Setup
1. Clone or download this repository.
2. Create and activate a Python virtual environment.
3. Install dependencies with `pip install -r requirements.txt`.
4. Create a local `.env` file and set your API key if required. Never commit `.env` or API keys.
5. Run the application using the startup instructions in `app.py`.

## Data and Security
The local database and uploaded user content are excluded. Use fictional test data during development and never commit personal information, passwords, or API secrets.

## Academic Project
Student project demonstrating a web-based civic issue reporting and management workflow.
