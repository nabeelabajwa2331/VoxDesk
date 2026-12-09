"""VoxDesk AI receptionist: a LiveKit Agents worker.

Run next to the API (from backend/):  .venv\\Scripts\\python -m voice_agent dev

Pipeline: Deepgram (speech-to-text) -> Gemini or OpenAI (language model + tools) -> ElevenLabs
(speech). The tools call app/services/ai_receptionist.py, which reuses the dashboard's
booking rules. Settings come from backend/.env (see .env.example, "AI receptionist").
"""
