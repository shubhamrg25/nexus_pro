# NEXUS PRO — Enterprise Retail SaaS Platform

Full-stack production application: Flask REST API + SQLite + JWT Auth + React Frontend

---

## 🚀 Quick Start (Local)

```bash
# 1. Clone / extract the project
cd nexus-pro

# 2. Install Python dependencies
pip install -r requirements.txt

# 3. Run
python start.py
```

Open **http://localhost:5000** in your browser.

**Demo Login:** `admin@nexuspro.io` / `Admin@123`

---

## 📁 Project Structure

```
nexus-pro/
├── backend/
│   ├── app.py          ← Flask REST API (40+ endpoints)
│   ├── database.py     ← SQLite schema + seed data
│   └── nexus.db        ← SQLite database (auto-created)
├── frontend/
│   └── index.html      ← Full React SPA (no build step)
├── start.py            ← One-command startup
├── requirements.txt    ← Python dependencies
├── Dockerfile          ← Container deployment
└── README.md
```

---

## 🔐 User Roles & Demo Accounts

| Role | Email | Password | Access |
|------|-------|----------|--------|
| Super Admin | admin@nexuspro.io | Admin@123 | Everything |
| Manager | rahul@nexuspro.io | Manager@123 | Manage + Reports |
| Cashier | priya@nexuspro.io | Cash@123 | POS + Bills only |

---

## 📡 API Reference

### Auth
| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | /api/auth/login | Login → JWT token |
| GET  | /api/auth/me | Current user info |
| POST | /api/auth/change-password | Change password |

### Dashboard
| GET | /api/dashboard?branch_id=1 | Live KPIs + charts |

### Products
| GET | /api/products?branch_id=1&q=search | List products |
| GET | /api/products/barcode/{barcode} | Lookup by barcode |
| POST | /api/products | Create product |
| PUT | /api/products/{id} | Update product |
| DELETE | /api/products/{id} | Deactivate |

### Billing / POS
| GET | /api/bills | List bills (paginated) |
| GET | /api/bills/{id} | Bill detail + items |
| POST | /api/bills | **Create bill** (updates stock + accounts + loyalty) |
| POST | /api/bills/{id}/refund | Refund (restores stock) |

### Customers
| GET | /api/customers | List + stats |
| POST | /api/customers | Add customer |
| PUT | /api/customers/{id} | Update |
| GET | /api/customers/{id}/history | Bills + loyalty history |

### Inventory
| GET | /api/inventory?branch_id=1 | Full inventory + low stock |
| POST | /api/inventory/adjust | Manual stock adjustment |

### Accounts / Finance
| GET | /api/accounts | Ledger + payment split |
| POST | /api/accounts | Add ledger entry |

### Marketing
| GET | /api/campaigns | Campaigns + automations |
| POST | /api/campaigns | Create campaign |
| PUT | /api/campaigns/{id} | Update campaign |
| POST | /api/automations/{id}/toggle | Pause/resume automation |

### Analytics
| GET | /api/analytics?branch_id=1&days=30 | Full analytics |

### Reports
| GET | /api/reports/gst | GST report by slab |
| GET | /api/reports/sales | Sales summary |

---

## 🌍 Production Deployment Options

### Option 1: VPS / Cloud VM (Ubuntu/Debian)

```bash
# Install dependencies
sudo apt update && sudo apt install python3-pip -y
pip3 install -r requirements.txt gunicorn

# Run with gunicorn (production WSGI)
cd nexus-pro
gunicorn --bind 0.0.0.0:5000 --workers 4 --chdir backend app:app

# Or use systemd service (recommended)
# Copy nexus-pro.service to /etc/systemd/system/
# sudo systemctl enable nexus-pro && sudo systemctl start nexus-pro
```

### Option 2: Docker

```bash
docker build -t nexus-pro .
docker run -d -p 5000:5000 -v nexus-data:/data --name nexus nexus-pro
```

### Option 3: Railway / Render / Heroku

```bash
# Set environment variables:
# PORT=5000
# NEXUS_SECRET=your-secret-key-here

# Deploy command: python start.py
# Or with gunicorn: gunicorn --bind 0.0.0.0:$PORT backend.app:app
```

### Option 4: Nginx Reverse Proxy (Production)

```nginx
server {
    listen 80;
    server_name yourdomain.com;

    location / {
        proxy_pass http://127.0.0.1:5000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }
}
```

---

## ⚙️ Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| PORT | 5000 | Server port |
| NEXUS_SECRET | (hardcoded) | JWT secret — **change in production!** |
| DEBUG | false | Enable debug mode |
| DB_PATH | backend/nexus.db | SQLite database path |

---

## 🔒 Security Checklist for Production

- [ ] Change `NEXUS_SECRET` to a strong random key
- [ ] Change all demo passwords
- [ ] Set up HTTPS with SSL certificate (Let's Encrypt)
- [ ] Configure Nginx as reverse proxy
- [ ] Enable firewall, allow only ports 80/443
- [ ] Set up automated DB backups
- [ ] Use environment variables for secrets

---

## 🗄️ Database

SQLite is used for simplicity and zero-config deployment.
For high-traffic production (>100 concurrent users), migrate to PostgreSQL:

```python
# In database.py, replace sqlite3 with psycopg2:
import psycopg2
conn = psycopg2.connect(os.environ['DATABASE_URL'])
```

---

## 🏗️ Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.12 + Flask 3.x |
| Database | SQLite (WAL mode) |
| Auth | JWT (PyJWT) + Werkzeug password hashing |
| Frontend | React 18 + Babel (no build step) |
| Fonts | Plus Jakarta Sans + Fira Code (Google Fonts) |
| Deployment | Python stdlib only — no npm/webpack needed |

---

*NEXUS PRO v1.0.0 — Built for Enterprise Retail*
