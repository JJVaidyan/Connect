# Connect — Python version

Run from the `career-match` folder:

```sh
python3 python-version/app.py
```

Then open http://localhost:8080. Uses Python 3.9+ and only standard-library modules. No compiler or package installation is needed.

## Source files

- `app.py`: HTTP server, native browser forms, uploads, rendering and application routes.
- `auth.py`: recruiter/employee accounts, PBKDF2 password hashing and session cookies.
- `models.py`: career questions, profile data classes and SQLite persistence.
- `ai.py`: optional server-side OpenAI evidence analysis.
- `styles.py`: the black-and-white stylesheet.

The browser receives generated HTML/CSS. There is no JavaScript or C++ dependency.

Includes career selection, 12 prompts (choose 1–5), optional answer pictures and project links, recruiter matching, section likes and comments, shortlists, local keyword scanning and optional AI. Profiles and recruiter notes persist locally. Feedback is private to its recruiter and is cleared when a candidate replaces their profile.

The default account and profile databases are the existing `accounts.sqlite3` and `connect-data.sqlite3` in the parent folder. The Python implementation uses the same schemas and password-hash settings as the C++ version; existing accounts, sessions and profiles continue to work. `CAREER_AUTH_DB` and `CONNECT_DATA_DB` can override those paths. `CONNECT_PORT` overrides port 8080.

Set `OPENAI_API_KEY` and `OPENAI_MODEL` on the server for live AI. Without those settings the interface provides local keyword scanning and a clear configuration message. Images are never sent to AI. A live model response has not been tested without an API key.

This is a local development server, bound to loopback. The standard-library HTTP server is not a production hosting solution. Public deployment would require a production Python server, HTTPS, Secure cookies and production account controls.

Run integration checks from the parent folder:

```sh
python3 tests/python_integration.py
```

Tests use port 8081 and temporary databases; they do not change personal account data.

Career paths support typing with native browser suggestions and a custom-career field. Choose a path, then select **Load personalized questions** to get 12 career-specific choices; answer 1–5. Each bank uses relevant skills, a realistic scenario and career-specific experience prompts. Custom careers keep their entered name and use a labeled related template or general fallback. Existing answers and pictures are retained when changing careers; review answers against their new prompts before saving.
