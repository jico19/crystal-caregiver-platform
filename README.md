# CarePlatform — Multi-State Home Care Operations & Compliance Platform

A full-stack healthcare operations platform unifying public marketing sites and role-based portals (**Super Admin**, **Regional Admin**, **Caregiver**, and **Client / Family**) across **Florida (FL)**, **Indiana (IN)**, and **Georgia (GA)** home care branches.

> **Disclaimer:** All seeded records, credentials, PDF packets, and regulatory disclosures in this repository are **synthetic demo data** created solely for portfolio demonstration.

---

## Architecture Overview

```mermaid
flowchart LR
  subgraph Client["Frontend (React 19 + Vite + Tailwind v4)"]
    PUB["Public State Sites\n(/florida, /indiana, /georgia)"]
    CG["Caregiver Portal\n(Onboarding, Docs, Training, Schedule)"]
    CL["Client & Family Portal\n(Intake, Agreements, Auth Notices, Care Plan)"]
    ADM["Admin & Super Admin Portals\n(Referrals, Compliance, Auth, Reports, Audit)"]
  end

  subgraph API["Backend (Django + DRF API v1)"]
    AUTH["SimpleJWT Auth + StrictJWT\n(Rotation, Blacklisting, Ownership Check)"]
    RBAC["State-Scoped RBAC\n(IsStateScopedAdmin, ScopedStateQuerySetMixin)"]
    DOM["Domain Services\n(Compliance Engine, E-Sign Hash, Referral→Client)"]
    NOTIF["Audit Trail & In-App Notifications"]
    STOR["Document Storage Service\n(Action-Scoped Tokens, Magic-Byte Checks)"]
  end

  subgraph Data["Persistence & Files"]
    DB[("SQLite (local) / PostgreSQL (prod)")]
    FS[("Local Media / AWS S3 (SSE-KMS)")]
  end

  Client -->|"Bearer JWT + REST/JSON"| AUTH
  AUTH --> RBAC --> DOM
  DOM --> NOTIF
  DOM --> STOR
  DOM --> DB
  STOR --> FS
```

---

## Core Modules & Engineering Highlights

### 1. Multi-State Jurisdiction RBAC
- Four role tiers enforced server-side (`super_admin`, state-scoped `administrator`, `caregiver`, `client`) via `StrictJWTAuthentication`, `IsStateScopedAdmin`, and `ScopedStateQuerySetMixin`.
- Regional administrators are restricted to their assigned state (`FL`, `IN`, or `GA`) across referrals, caregiver applications, client admissions, authorizations, schedules, documents, and announcements—preventing cross-state foreign-key injection.
- Super Admins maintain cross-state oversight, user status/role management, and global reporting.

### 2. Caregiver Onboarding & Unified Compliance Engine
- Atomic public application (`POST /api/v1/caregivers/apply-public`) with multi-stroke HTML5 canvas e-signature and canonical **SHA-256 content hash**.
- Unified document compliance engine (`calculate_document_compliance`) evaluating required vs. optional credentials, expiration windows (30-day expiring-soon threshold), and **automatic renewal superseding** (uploading a valid renewed CPR card clears compliance even if an older expired record remains in history).
- Pre-assignment compliance gate blocks assigning caregivers with missing or expired mandatory credentials.

### 3. In-Service Continuing Education & PDF Certificates
- Course enrollment with 30-day onboarding completion deadlines.
- Interactive **knowledge-check quiz** (2/3 passing threshold) and self-attestation dialog required before marking modules complete.
- Dynamic **ReportLab PDF certificate generation** with XML-escaped dynamic fields and authenticated blob downloads.

### 4. Client Intake, Agreements, Care Plans & Prior Authorizations
- Digital client intake with electronic signature, plus statutory agreement templates clients can review and sign online.
- Atomic care-plan management, recurring weekly schedules with computed shift hours, and caregiver-visible own schedules.
- **Realistic Prior Authorization workflow:** clients upload official **Authorization Notice** documents (creating a `PENDING-*` authorization and notifying coordinators); administrators manage payer-issued PA numbers, HCPCS codes (`T1019`, `S5125`, `S5130`), and unit burndown.
- **Atomic Referral → Client Conversion:** converting an inbound lead provisions a `Client` profile, links `converted_client`, and writes an audit record.
- **State-specific regulatory packets & licensing disclosures:** accurate oversight agencies (`FL AHCA`, `IN IDOH / FSSA`, `GA DCH / HFRD`) with valid generated PDF checklists.

### 5. Security & Compliance Controls
- **Action-scoped signed document tokens:** upload and download URLs use distinct signed action claims (`upload:` vs `download:`) expiring in `900s` (configurable via `S3_PRESIGNED_EXPIRATION_SECONDS`).
- **Upload hardening:** path-traversal filename sanitization, extension allowlist (`.pdf`, `.png`, `.jpg`, `.jpeg`), magic-byte header inspection, 15 MB size limit, and `Content-Disposition` sanitization.
- **Immutable document protection:** `approved` and `legal_hold=True` documents return `409 Conflict` against overwrite attempts.
- **Soft-delete & audit logging:** HIPAA-conscious `SoftDeleteModel` across core domain entities (including authorization deletion override) paired with sanitized audit logging and event-driven in-app notifications.
- **Production hardening:** strict `SECRET_KEY` check, `CORS_ALLOW_ALL_ORIGINS = False`, HTTPS/HSTS/secure-cookie headers, password validators, strict public registration role allowlist (`caregiver`, `client`), and refresh-token ownership verification on logout.

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Frontend** | React 19, Vite 8, Tailwind CSS v4, Radix UI, Lucide React, React Router v7, TanStack Query v5, React Hook Form, Zod, Recharts |
| **Backend** | Python, Django 6, Django REST Framework, SimpleJWT (rotation + blacklisting), django-cors-headers, ReportLab, Boto3 |
| **Database & Storage** | SQLite (local default) / PostgreSQL 16+ (env-driven), Local Media / AWS S3 (SSE-KMS presigned URLs) |
| **Testing & Lint** | Pytest, pytest-django, Oxlint |

---

## Local Setup & Quick Start

### Backend (`backend/`)

```bash
cd backend
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env

python manage.py migrate
python manage.py seed_initial_data
python seed_all_features.py
python manage.py runserver
```

The API runs at `http://localhost:8000/api/v1` (health check: `http://localhost:8000/api/health/`).

### Frontend (`frontend/`)

```bash
cd frontend
npm ci
cp .env.example .env
npm run dev
```

The app runs at `http://localhost:5173` and proxies `/api` and `/media` requests to port `8000`.

### Running Tests & Lint

```bash
# Backend tests (from backend/)
python -m pytest

# Frontend lint & production build (from frontend/)
npm run lint
npm run build
```

---

## Synthetic Demo Accounts

After running `seed_initial_data` and `seed_all_features.py`:

| Role | Scope | Email | Password |
| --- | --- | --- | --- |
| **Super Admin** | All States (FL, IN, GA) | `admin@caregiverplatform.com` | `AdminPassword123!` |
| **Regional Admin** | Florida (FL) | `admin.fl@caregiverplatform.com` | `password123` |
| **Regional Admin** | Indiana (IN) | `admin.in@caregiverplatform.com` | `password123` |
| **Regional Admin** | Georgia (GA) | `admin.ga@caregiverplatform.com` | `password123` |
| **Caregiver** | Florida (FL) | `caregiver.fl@caregiverplatform.com` | `password123` |
| **Client** | Florida (FL) | `client.fl@caregiverplatform.com` | `password123` |

---

## Project Structure

```text
├── backend/
│   ├── apps/
│   │   ├── admin_portal/     # Dashboard, reports, referrals, caregiver/client admin APIs
│   │   ├── authentication/   # StrictJWT auth, login, register, logout, /me
│   │   ├── authorizations/   # Medicaid HCPCS prior authorizations & soft-delete
│   │   ├── care/             # Care plans, activities, weekly schedules, assignments
│   │   ├── caregivers/       # Public e-signed applications, profiles, schedules
│   │   ├── clients/          # Intake, statutory agreements, notice uploads
│   │   ├── compliance/       # Audit logs, announcements, in-app notifications
│   │   ├── core/             # RBAC permissions, state mixins, storage, pagination
│   │   ├── documents/        # Upload intent/validation, unified compliance engine
│   │   ├── marketing/        # State-specific services, forms, careers, licensing, leads
│   │   └── training/         # Courses, enrollments, quiz attestation, ReportLab PDF certs
│   ├── config/               # Settings (base, development, production) & URL routing
│   └── seed_all_features.py  # Comprehensive synthetic multi-state demo data
└── frontend/
    ├── public/packets/       # Valid state-specific PDF onboarding checklists (FL, IN, GA)
    └── src/
        ├── components/ui/    # Radix/Tailwind UI primitives
        ├── features/         # Role portals: public, auth, caregiver, client, admin
        ├── routes/           # Route definitions and role guards
        └── shared/           # API client, contexts, hooks, layouts, schemas, utils
```

---

## License

Portfolio demonstration project. All demo data and names are synthetic.
