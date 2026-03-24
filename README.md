# Elevator CRM

A production-grade CRM system built with **Django REST Framework** for managing elevator company operations end-to-end: sales pipeline, multi-stage contracts, maintenance scheduling, inventory & warehouse management, financial tracking, and team coordination.

> Built for a real elevator company in Saudi Arabia, handling **10 user roles**, **9-stage contract lifecycle**, **7 inventory transaction types**, and full **Arabic/English bilingual** support.

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Backend** | Django 5.2 &middot; Django REST Framework |
| **Database** | PostgreSQL |
| **Authentication** | JWT (SimpleJWT) with token blacklist |
| **PDF Generation** | ReportLab (contracts, receipts, maintenance reports, quotes) |
| **Excel Reports** | openpyxl &middot; xlsxwriter &middot; pandas |
| **Messaging** | WhatsApp (GreenAPI) &middot; Email (SMTP) |
| **i18n** | Arabic (primary) + English &middot; Hijri date conversion |
| **API Docs** | drf-spectacular (Swagger / OpenAPI) |
| **Dev Tools** | Ruff &middot; pre-commit &middot; uv |

---

## User Roles & Access Control

The system implements **granular role-based access control** across 10 roles. Each role sees only the data relevant to their scope:

| Role | Access Scope |
|------|-------------|
| **Admin** | Full system access |
| **Accountant** | Financial data, contract approvals |
| **Sales Coordinator** | Team clients, quotes, contracts |
| **Sales Representative** | Own clients, quotes, contracts |
| **Maintenance Manager** | All maintenance contracts & visits |
| **Maintenance Technician** | Assigned visits & borrowed inventory |
| **Warehouse Keeper** | Inventory & stock transactions |
| **Sub-Warehouse Manager** | Sub-warehouse operations |
| **Factory Manager** | Manufacturing requests & production |

---

## Core Modules

### Sales & CRM

| Module | Key Features |
|--------|-------------|
| **Clients** | Bilingual client profiles (AR/EN), source tracking, activity history with attachments, reminders with email notifications, role-scoped visibility |
| **Quotes** | Auto-numbered (JO-prefix), tax calculation (15% VAT), PDF generation with bilingual headers/footers, approval workflow |
| **Teams** | Branch-based hierarchy: Branch -> Team -> Coordinator -> Sales Reps, aggregate contract value tracking |

### Contracts & Lifecycle

**9-stage contract workflow with approval gates:**

```
Pending -> Stage 1 -> Pre-Stage 2 -> Stage 2 -> Pre-Stage 3 -> Stage 3 -> Pre-Maintenance -> Maintenance -> Cleared
```

| Feature | Details |
|---------|---------|
| **Stage Transitions** | Approval/rejection workflow with email notifications |
| **Manufacturing Requests** | Production orders linked to contracts |
| **Contract Notes** | Read tracking, approval workflow, execution status |
| **Phase Tracking** | Start/end dates, completion logic per phase |
| **Installments** | Percentage-based payment plans with status tracking |
| **PDF Export** | 4-page bilingual contract documents |
| **Geographic Tagging** | 17 regions, districts, cities across Saudi Arabia |

### Maintenance

| Feature | Details |
|---------|---------|
| **Maintenance Contracts** | Internal (from installation) or external, linked to elevators |
| **Schedule Visits** | Auto-calculated next-visit dates based on frequency |
| **Visit Completion** | Client signatures, items replaced, PDF reports |
| **Technician Assignment** | Per-elevator technician mapping with file-based import |
| **Transfer Requests** | Elevator maintenance reassignment workflow |

### Inventory & Warehouse

| Feature | Details |
|---------|---------|
| **Product Types** | General, Combined (with component breakdown), Tools |
| **Warehouse Types** | Main, Sub, Tools - each with manager assignment |
| **7 Transaction Types** | Stock In, Stock Out, Exchange, Return, Borrow, Manufacturing, Adjustment |
| **Stock Balance** | Quantity + average price per warehouse/product |
| **Borrow Tracking** | Technician inventory borrowing with return tracking |
| **Extra Units** | Unit conversion (e.g., box = 10 pieces) |

### Financial

| Feature | Details |
|---------|---------|
| **Payments** | Contract-linked with PDF receipt generation |
| **Installments** | Auto-calculated from payment strategy, status tracking (Unpaid/Partial/Paid) |
| **Cost Center** | Contract-level financial reporting |

### Analytics Dashboard

| Endpoint | Data |
|----------|------|
| **Overview** | Total clients, quotes, active contracts, payments, city distribution |
| **Metrics** | Contracts/payments/visits over time (daily, weekly, monthly, yearly) |
| **Top Five** | Most exchanged products, product quantity status |

### Export Engine

Generic export system supporting **Excel (XLSX)** for:
- Users, Clients, Contracts, Quotes, Teams, Suppliers
- Maintenance contracts, schedule visits, completion visits
- Warehouses, Products, Prices, Stock movements
- Cost center reports, inventory transaction reports

---

## API Structure

Base URL: `/api/v1/`

```
/api/v1/
  |-- users/                          # User management
  |-- login/ | logout/ | refresh/     # JWT authentication
  |-- branches/                       # Branch management
  |
  |-- clients/                        # CRUD + activities, reminders
  |-- quotes/                         # CRUD + PDF download
  |-- contracts/                      # CRUD + stages, notes, installments
  |     |-- {id}/maintenance/         # Linked maintenance contracts
  |     |-- {id}/stage-transitions/   # Approval workflow
  |     |-- {id}/elevators/           # Linked elevators
  |     |-- {id}/download-pdf/        # PDF export
  |
  |-- maintenance-contracts/          # CRUD + visits, schedule, notes
  |     |-- {id}/visits/              # Completed visits
  |     |-- {id}/schedule-visits/     # Scheduled visits
  |     |-- cities-regions-districts/ # Geographic data
  |
  |-- payments/                       # CRUD + PDF receipt
  |-- installments/                   # Payment plans
  |
  |-- categories/ | products/         # Product catalog
  |-- warehouses/                     # Warehouse management
  |     |-- {id}/stock-balance/       # Stock levels
  |     |-- {id}/transactions/        # Movement history
  |-- transactions/                   # All stock transactions
  |
  |-- suppliers/                      # Supplier management
  |-- teams/                          # Team + member management
  |-- elevators/                      # Elevator units
  |
  |-- dashboard/
  |     |-- overview/                 # Summary stats
  |     |-- metrics/                  # Time-series data
  |     |-- top-five/                 # Top products
  |
  |-- export/                         # Generic Excel export
  |-- reports/                        # clients, users, quotes, teams, suppliers
```

---

## Project Structure

```
elevator-crm/
├── apps/
│   ├── authentication/    # Custom user model, JWT, role-based permissions
│   ├── clients/           # Client profiles, activities, reminders
│   ├── contracts/         # 9-stage lifecycle, maintenance, manufacturing
│   ├── core/              # Constants, mixins, utilities, permissions, validators
│   ├── dashboard/         # Analytics APIs (overview, metrics, top-5)
│   ├── elevators/         # Elevator units & specs
│   ├── export/            # Generic Excel/PDF export engine
│   ├── inventory/         # Products, warehouses, stock, transactions
│   ├── payments/          # Payments, installments, PDF receipts
│   ├── purchasing/        # Suppliers
│   ├── quotes/            # Quote generation & PDF export
│   └── teams/             # Branch-based team hierarchy
├── config/
│   ├── settings/          # Split settings (base / dev / prod)
│   ├── urls.py            # API routing
│   └── wsgi.py
├── locale/                # Arabic translations
├── .env.example           # Environment variables template
├── pyproject.toml         # Dependencies (managed with uv)
└── manage.py
```

---

## Getting Started

### Prerequisites

- Python 3.13+
- PostgreSQL
- [uv](https://docs.astral.sh/uv/) (recommended) or pip

### Installation

```bash
# Clone the repository
git clone https://github.com/hamzaekhwan/elevator-crm.git
cd elevator-crm

# Install dependencies
uv sync

# Configure environment
cp .env.example .env
# Edit .env with your database and API credentials

# Run migrations
uv run python manage.py migrate

# Create superuser
uv run python manage.py createsuperuser

# Seed demo data (optional)
uv run python manage.py create_technicians
uv run python manage.py seed_sales_team

# Start development server
uv run python manage.py runserver
```

### Environment Variables

See `.env.example` for the full list. Key variables:

| Variable | Purpose |
|----------|---------|
| `SECRET_KEY` | Django secret key |
| `POSTGRES_DATABASE_*` | PostgreSQL connection |
| `EMAIL_HOST_*` | SMTP email configuration |
| `GREEN_API_*` | WhatsApp messaging (GreenAPI) |
| `SITE_URL` | Base URL for email links |

---

## License

This project is shared for portfolio and demonstration purposes.
