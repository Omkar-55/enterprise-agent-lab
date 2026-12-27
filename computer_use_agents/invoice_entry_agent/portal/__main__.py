"""Run the mock AP portal on its own: python -m invoice_entry_agent.portal  (user apclerk / demo-only-password)."""
import uvicorn

from .app import app

if __name__ == "__main__":
    print("LedgerLine AP 7 (mock) on http://127.0.0.1:8601  - sign in as apclerk / demo-only-password")
    uvicorn.run(app, host="127.0.0.1", port=8601, log_level="warning")
