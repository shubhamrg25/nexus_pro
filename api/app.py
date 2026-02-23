"""
NEXUS PRO - Vercel Serverless Entry Point
This file wraps the Flask app for Vercel's serverless environment
"""

import sys
import os
from pathlib import Path

# Get the project root directory
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / 'backend'))

# Import the Flask app
from backend.app import app

# Initialize database if needed (only once on cold start)
try:
    from backend.database import init_db
    db_path = PROJECT_ROOT / 'backend' / 'nexus.db'
    if not db_path.exists():
        init_db()
except Exception as e:
    print(f"Database initialization skipped: {e}")

# This is the WSGI application Vercel will call
application = app

# Also support 'app' name
def handler(event, context):
    """AWS Lambda compatible handler"""
    return app(event, context)

# For local testing
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)
