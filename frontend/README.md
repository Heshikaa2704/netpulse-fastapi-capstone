# NetPulse Dashboard

Start the FastAPI backend from the project root:

```bash
python -m uvicorn app.main:app --reload
```

From `frontend/`, install dependencies and start Vite:

```bash
npm install
npm run dev
```

Open the URL printed by Vite. Its development proxy forwards `/devices` to the backend at `http://127.0.0.1:8000`.

To type-check and create a production build, run `npm run build`. The production build requires an equivalent `/devices` reverse proxy when deployed.
