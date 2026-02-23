#!/usr/bin/env python3
"""
NEXUS PRO — Production Startup
Initializes DB, seeds data, and starts the Flask server.
"""
import os, sys

# Add backend to path
sys.path.insert(0, os.path.join(os.path.dirname(__file__), 'backend'))

from database import init_db, seed_db

print("=" * 55)
print("  NEXUS PRO — Enterprise Retail Platform")
print("  Version 1.0.0 | Production Ready")
print("=" * 55)

print("\n[1/3] Initializing database…")
init_db()

print("[2/3] Loading seed data…")
seed_db()

print("[3/3] Starting server…\n")

# Set env
os.environ.setdefault("PORT", "5000")
os.environ.setdefault("DEBUG", "false")

port = int(os.environ.get("PORT", 5000))

print(f"  🌐 App URL:   http://localhost:{port}")
print(f"  📡 API Base:  http://localhost:{port}/api")
print(f"  💾 Database:  backend/nexus.db")
print(f"  🔑 Default login: admin@nexuspro.io / Admin@123")
print()
print("  Press Ctrl+C to stop\n")
print("-" * 55)

from app import app
app.run(host="0.0.0.0", port=port, debug=False)
