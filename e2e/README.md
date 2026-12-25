# FaceTrack E2E harness (API-driven, track 1)

`e2e_loop.py` walks the whole platform loop against live dev servers and exits
non-zero on any failure, appending evidence to `E2E_BUGLOG.md`:

- G0 fixture · G1 register (Track 1 + Track 2) → verify → approve → trial
- G2 staff invite → accept → login · G3 academics (faculty → student → course
  registration) · G4 consent → photo → training
- G5 camera key → session → frame MATCH → stranger → unknown → pause/resume →
  stop → finalize (signed receipt) → approve-all → records
- G6 reporting + CSV export · G7 student self-service · G8 approvals/audit/ops

## Run

```bash
# Terminal 1 — API with the deterministic face-engine stub (no model download):
FACE_ENGINE_BACKEND=stub backend/.venv/bin/python backend/manage.py runserver 0.0.0.0:8000

# Terminal 2:
backend/.venv/bin/python e2e/e2e_loop.py
```

The stub (`backend/apps/embeddings/engine.py::_StubApp`) returns the same 512-D
vector for identical pixels and near-orthogonal vectors otherwise, so the full
match/threshold/record pipeline is exercised deterministically. It refuses to
initialise unless `DEBUG=True` — production always uses the real `insightface`
backend (default; downloads `buffalo_l` from GitHub on first use).

Each run creates timestamped institutions (`E2E…`/`E2C…`), so re-runs never
collide. G9 (console-email subjects) is verified in the API server log.
