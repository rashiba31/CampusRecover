# AI-Powered Campus Lost-and-Found & Intelligent Item Recovery System

A complete, full-stack final-year capstone web application that enables college students, faculty members, department administrators, and main administrators to report lost belongings, register found items, automatically rank potential matches using explainable AI, and manage secure ownership verification and recovery tracking.

---

## Key Features

- **Role-Based Access Control (JWT + bcrypt):** Student, Faculty, Department Admin, and Main Admin roles with college email domain validation and server-side RBAC enforcement.
- **Lost & Found Reporting:** Full metadata forms with validated photo uploads (magic-byte verification via Pillow, 5 MB limit, UUID filenames) and private identifying fields hidden from public view.
- **5-Algorithm AI Matching Engine (Zero Hardcoded Scores):**
  1. **TF-IDF Vectorization** (`scikit-learn` unigrams + bigrams, sublinear TF)
  2. **Cosine Similarity** comparing lost and found text vectors
  3. **RapidFuzz** approximate string matching (`token_set_ratio`, `partial_ratio`)
  4. **Visual Feature Extraction** — **TensorFlow Keras MobileNetV2** (1280-D ImageNet embeddings) when TensorFlow is installed, with an honest real-time **OpenCV / Pillow + NumPy multi-descriptor CV fallback** (HSV color histograms, 2×2 spatial color grid, Sobel edge/orientation histograms, luminance & aspect ratio) on runtimes without TensorFlow (e.g. Python 3.14)
  5. **Weighted Similarity Scoring:**
     - Text similarity: **35%** (TF-IDF Cosine 55% + RapidFuzz 45%)
     - Image similarity: **35%** (re-normalized transparently if one/both photos are absent)
     - Category similarity: **15%**
     - Location similarity: **10%**
     - Date similarity: **5%**
  - AI match results are strictly **advisory** and never automatically grant ownership.
- **Ownership Claim Verification:** Submit proof statements & evidence photos, request additional evidence, approve/reject claims, auto-reject competing pending claims on approval, and generate verification codes on handover.
- **In-App Notifications + Optional Email (SMTP):** Alerts for potential matches, evidence requests, claim decisions, and returns.
- **7-Stage Recovery Tracking & Audit Trail:** `Reported` → `Potential Match` → `Claim Submitted` → `Under Verification` → `Approved` → `Returned` → `Closed` with immutable `recovery_records` history.
- **Analytics & CSV Export:** Real database KPIs, responsive SVG charts (category bar chart, status donut, monthly trend, department performance, AI match distribution), and downloadable CSV reports.

---

## Project Structure

```
Take Home Assignment/
├── backend/
│   ├── app.py                   # Flask app factory, blueprints, error handlers
│   ├── config.py                # MySQL URI + SQLite local demo mode, JWT, uploads, AI weights
│   ├── extensions.py            # SQLAlchemy, JWTManager, Bcrypt instances
│   ├── requirements.txt
│   ├── .env.example
│   ├── database/
│   │   ├── schema.sql           # Complete MySQL 8.x DDL (9 relational tables)
│   │   └── seed.py              # Realistic college dataset + synthetic PNGs + real AI match run
│   ├── models/                  # Department, User, Category, LostItem, FoundItem, ItemMatch, Claim, Notification, RecoveryRecord
│   ├── services/                # ai_matcher.py, image_utils.py, notifications.py, status_tracker.py
│   ├── routes/                  # auth, meta, items, matches, claims, notifications, admin, dept_admin
│   └── tests/                   # pytest end-to-end API & AI test suite
└── frontend/
    ├── package.json
    ├── vite.config.js
    ├── index.html
    └── src/
        ├── api/client.js        # Axios client with JWT interceptor
        ├── context/             # AuthContext, ToastContext
        ├── components/          # Layout, ProtectedRoute, StatusBadge, MatchScoreRing, ItemCard, Charts, Modal
        └── pages/               # All 15+ portal pages
```

---

## Pages Implemented

1. Landing Page (`/`)
2. Login Page (`/login`)
3. Registration Page (`/register`)
4. Student / Faculty Dashboard (`/dashboard`)
5. Report Lost Item Page (`/report-lost`)
6. Report Found Item Page (`/report-found`)
7. Browse Items Page (`/browse`)
8. AI Matching Results Page (`/ai-matches`)
9. My Reports Page (`/my-reports`)
10. Claims & Verification Page (`/claims`)
11. Notifications Page (`/notifications`)
12. Main Admin Dashboard (`/admin`)
13. Department Admin Dashboard (`/dept-admin`)
14. User, Department & Category Management Page (`/admin/users`)
15. Reports & Analytics Page (`/admin/analytics`)
16. Item Detail & Recovery Timeline Page (`/items/:type/:id`)

---

## Demo Login Credentials

| Role | Email | Password |
| :--- | :--- | :--- |
| **Main Admin** | `admin@college.edu` | `Admin@123` |
| **Dept Admin (CSE)** | `cse.admin@college.edu` | `Dept@123` |
| **Dept Admin (ECE)** | `ece.admin@college.edu` | `Dept@123` |
| **Faculty** | `kavitha.iyer@college.edu` | `Faculty@123` |
| **Student** | `ananya.verma@college.edu` | `Student@123` |
| **Student** | `rohan.patel@college.edu` | `Student@123` |

---

## Setup & Execution Instructions

### 1. Backend Setup (Flask + Python)

```bash
cd backend
python -m venv venv
# Windows:
venv\Scripts\activate
# macOS/Linux:
source venv/bin/activate

pip install -r requirements.txt
```

*(Optional for full deep-learning MobileNetV2 + OpenCV pipeline on Python 3.9–3.12:)*
```bash
pip install tensorflow opencv-python-headless
```

Copy environment settings:
```bash
copy .env.example .env   # Windows (or cp .env.example .env on macOS/Linux)
```

#### Option A: MySQL 8.x (Recommended Production Database)
1. Import `backend/database/schema.sql` into MySQL:
   ```bash
   mysql -u root -p < database/schema.sql
   ```
2. Update `backend/.env`:
   ```env
   USE_SQLITE=false
   DATABASE_URL=mysql+pymysql://root:your_password@localhost:3306/campus_lost_found
   ```

#### Option B: Zero-Setup Local SQLite Mode (Default for quick demo)
Keep `USE_SQLITE=true` in `backend/.env`. All 9 relational tables are created automatically.

#### Seed Sample Data & Run Backend
```bash
python database/seed.py --reset
python app.py
```
Backend API runs at `http://127.0.0.1:5000`.

### 2. Run Backend Tests
```bash
cd backend
pytest -v
```

### 3. Frontend Setup (React + Vite)

Requires **Node.js 18+ (LTS)**.
```bash
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser.

To build for production:
```bash
npm run build
```

---

## REST API Overview

| Method | Endpoint | Access | Purpose |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/auth/register` | Public | Student/faculty registration (college email validated) |
| `POST` | `/api/auth/login` | Public | JWT login |
| `GET` | `/api/auth/me` | Auth | Current user profile |
| `GET` | `/api/items/browse` | Public | Search & filter lost/found items |
| `GET` | `/api/items/my-reports` | Auth | Current user's reports |
| `POST` | `/api/lost-items` | Auth | Report lost item + auto-run AI matching |
| `POST` | `/api/found-items` | Auth | Register found item + auto-run AI matching |
| `GET` | `/api/matches` | Auth | Ranked AI match candidates & breakdowns |
| `POST` | `/api/matches/run` | Auth | Re-run weighted AI matching pipeline |
| `POST` | `/api/claims` | Auth | Submit ownership verification claim |
| `POST` | `/api/claims/:id/submit-evidence` | Claimant | Respond with requested evidence |
| `POST` | `/api/claims/:id/review` | Admin | Under verification / request evidence / approve / reject / return / close |
| `GET` | `/api/notifications` | Auth | In-app notifications & unread count |
| `GET` | `/api/dept-admin/dashboard` | Dept/Main Admin | Department-scoped metrics & items |
| `GET` | `/api/admin/analytics` | Main Admin | Live KPIs, charts & recovery trail |
| `GET/POST/PATCH` | `/api/admin/users` | Main Admin | User management & role control |
| `POST/DELETE` | `/api/admin/departments` | Main Admin | Manage campus departments |
| `POST/DELETE` | `/api/admin/categories` | Main Admin | Manage item categories |
| `GET` | `/api/admin/reports/export` | Main Admin | CSV export (`?type=all\|lost\|found\|claims\|matches`) |
