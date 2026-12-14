# Europass CV Builder

A Europass-style CV builder: Django backend, Bootstrap 5 + HTMX frontend, and a
Cloudflare Worker edge that serves static assets and proxies dynamic traffic.

**Module 3 (this release): accounts, site settings, the CV library and every
Europass content section.** Print-ready A4 CVs can be saved as PDF in the
browser; Docker deployments also provide direct WeasyPrint downloads.

---

## What's included

### Accounts (`apps/accounts`)

| Feature | Route |
| --- | --- |
| Register (terms + password strength) | `/accounts/signup/` |
| Log in (email based, brute-force throttled) | `/accounts/login/` |
| Log out (POST only) | `/accounts/logout/` |
| Dashboard with profile completeness | `/accounts/dashboard/` |
| Profile (name, phone, headline, country, photo) | `/accounts/profile/` |
| Reusable Europass master profile | `/accounts/profile/master/` |
| Change password | `/accounts/password/change/` |
| Forgot password (branded HTML + text email) | `/accounts/password/reset/` |

- Custom `User` model: email is the login identifier (`USERNAME_FIELD = "email"`),
  no username field, editable profile fields and avatar.
- Login throttling keyed on the real client IP (`CF-Connecting-IP` →
  `X-Real-IP` → `X-Forwarded-For` → `REMOTE_ADDR`), default 8 attempts / 15 min.
- Every form works without JavaScript and is progressively enhanced with HTMX:
  invalid submissions return the partial with a `200` so errors swap in place,
  successful submissions send `HX-Redirect` for a full navigation.

### CV library (`apps/cvs`)

| Feature | Route |
| --- | --- |
| Dashboard: CV counts, recent CVs, profile progress | `/accounts/dashboard/` |
| Saved CVs (search, sort, paginate) | `/cvs/` |
| Create a new CV | `/cvs/new/` |
| Editor (settings, summary, sections, live preview) | `/cvs/<id>/` |
| Save personal details | `/cvs/<id>/personal/` |
| Refresh one section card | `/cvs/<id>/sections/<slug>/` |
| Add / edit a section entry | `/cvs/<id>/sections/<slug>/add/`, `…/<item>/edit/` |
| Delete a section entry (POST) | `/cvs/<id>/sections/<slug>/<item>/delete/` |
| Server-rendered preview partial | `/cvs/<id>/preview/` |
| Print-ready A4 page | `/cvs/<id>/print/` |
| Direct PDF download (Docker/WeasyPrint) | `/cvs/<id>/pdf/` |
| Delete a CV (confirm page or modal, POST) | `/cvs/<id>/delete/` |
| Duplicate a CV | `/cvs/<id>/duplicate/` (POST) |
| Create a cover letter linked to a CV | `/cvs/cover-letters/new/?cv=<id>` |

### Cover-letter library (`apps/cvs`)

| Feature | Route |
| --- | --- |
| Saved cover letters with search and version groups | `/cvs/cover-letters/` |
| Create or edit a letter | `/cvs/cover-letters/new/`, `/cvs/cover-letters/<id>/` |
| Create an independent application version | `/cvs/cover-letters/<id>/duplicate/` (POST) |
| A4 print preview and PDF export | `/cvs/cover-letters/<id>/print/`, `/cvs/cover-letters/<id>/pdf/` |

- Letters are independent, owner-scoped documents with guided employer, role,
  vacancy, date, subject, language, template and application-version fields.
- Three editable sections structure motivation, relevant skills/evidence and
  employer fit. Drafts remain separate; marking a letter ready requires all
  three sections.
- Vacancy text is stored with the letter and simple keywords are extracted
  locally. The editor supports 14 document languages; optional AI drafting
  writes the structured sections in the selected language using the linked CV.
- AI drafting requires Premium access, configured AI and the user's existing
  explicit data-sharing consent. The submitted CV details and vacancy text are
  sent only when the user requests generation. AI output must be reviewed.
- Three print styles target a single A4 page. Browser spellcheck is enabled and
  the editor warns above 500 words; actual page fit depends on the content.

- `CV` model: owner, internal title, target role, summary, template, language,
  per-document colors and font, personal details (name, email, phone, address,
  photo) and timestamps; ordering is `-updated_at` with an
  `(owner, -updated_at)` index.
- CV/PDF headings and labels follow the selected document language; user-entered
  content is not automatically translated. Color pickers and curated font choices
  style both the live preview and exported document.
- Ownership is enforced in every query (`cv_queryset(request.user)` +
  `get_object_or_404`), so another user's CV is a `404`, never a leak.
- Completion score (0–100) combines CV fields with the owner's profile and the
  content sections, so the dashboard can show “Ready to send” (80 %+) versus
  “In progress”. Empty CV values fall back to the account profile.
- Duplicates get a unique `(copy)` / `(copy 2)` title and copy every section;
  per-user cap is `CV_MAX_PER_USER` (default 50) and blocks both create and
  duplicate.
- List search/sort runs over HTMX and swaps only the results grid; delete uses a
  Bootstrap modal with a non-JS fallback to the confirmation page.

### CV information (`apps/cvs`)

Every Europass section lives on the editor page as its own card:

| Section | Model | Entry fields |
| --- | --- | --- |
| Personal details | `CV` fields | first/last name, email, phone, address, photo |
| Professional summary | `CV.summary` | career objective (1500 chars) |
| Work experience | `WorkExperience` | job title, company, location, dates, current, responsibilities (one bullet per line) |
| Education & training | `Education` | degree, institution, location, dates, grade |
| Skills | `Skill` | name, technical/digital/soft, level |
| Languages | `CVLanguage` | language, CEFR level, optional certificate |
| Projects | `Project` | title, description, link, dates |
| Certifications | `Certification` | name, issuer, issue date, link |
| References | `Reference` | name, job title, company, email, phone, relationship |
| Additional information | `AdditionalEntry` | award/interest/achievement, title, description |

- Sections are driven by a registry (`apps/cvs/sections.py`): one generic pair
  of views, one card/body template and one small display partial per section.
  Adding a section is a model, a form and a registry entry.
- Forms post to the same URL. HTMX swaps the section card in place and sets
  `HX-Trigger: cv-updated`; the sticky preview is then refreshed from
  `/cvs/<id>/preview/`. Without JS the forms are full-page forms that redirect
  back to the matching card anchor.
- Date ranges render as `Jan 2020 – Present`; `clean()` rejects end dates before
  start dates and clears the end date when “current” is ticked.
- The preview always shows the real personal details, up to two experience and
  education entries, skills, languages and projects.
- Photos are capped by `CV_PHOTO_MAX_UPLOAD_SIZE` (default 5 MB) and fall back
  to the account avatar when a CV has none.

### Site settings (`apps/core`)

Admin-controlled singleton (`SiteSettings`, always `pk=1`) with:

- site name, tagline, meta description, logo, favicon
- primary/accent theme colours (used by CSS variables and the admin theme)
- contact email, phone, address, footer text
- social links (LinkedIn, X, Facebook, Instagram, GitHub)
- feature toggles: registration open/closed, maintenance mode + message

Everything is cached in Redis (LocMem locally) and invalidated on save, so admin
edits appear immediately without a deploy. Values are exposed to templates as
`{{ brand }}` (not `{{ site }}` — Django's auth views inject their own `site`).

Website pages and their plain-text content blocks (Home, About, Terms and
Privacy) are managed separately in Django admin. Homepage features and steps
can be reordered and edited there; HTML is escaped when displayed.

The `MaintenanceModeMiddleware` returns a branded `503` for visitors while letting
staff, `/admin/`, static files, health checks and the login page through.

### Billing (`apps/billing`)

| Feature | Route |
| --- | --- |
| Free and Premium plan comparison | `/billing/` |
| Stripe Checkout (POST) | `/billing/checkout/<plan>/` |
| Stripe billing portal (POST) | `/billing/portal/` |
| Signed Stripe webhook | `/billing/stripe/webhook/` |

Premium unlocks the Executive, Creative and Portfolio CV layouts plus AI tools.
CV editing, free layouts and PDF downloads stay available without a subscription.

---

## Stack

- **Django 6.1** (Python 3.13)
- **Bootstrap 5** + **HTMX 2** + vanilla JS (no build step)
- **Neon Postgres** via `DATABASE_URL` (SQLite locally)
- **Redis** via `REDIS_URL` (LocMem locally)
- **Cloudinary** for media (local filesystem fallback)
- **Cloudflare Worker** for edge static assets + reverse proxy
- **WeasyPrint** for PDFs (Docker image only — see below)

---

## Quick start (local)

Requirements: Python 3.13+, Node 20+ (only for the Worker).
The `backend/` and `frontend/` directories are separate Git repositories. Open
two terminals at the workspace root, then use `Set-Location backend` in one and
`Set-Location frontend` in the other. Run `git push -u origin main` from each
repository when you're ready to publish.

```powershell
# From the workspace root, in the backend terminal:
Set-Location backend

# 1. Reuse the existing workspace environment, or create a backend-local one.
..\.venv\Scripts\Activate.ps1
# Alternatively:
# python3.13 -m venv .venv
# .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# 2. Environment
Copy-Item .env.example .env
#    then set DJANGO_SECRET_KEY to a long random string

# 3. Database
python manage.py migrate

# 4. Admin user
python manage.py createsuperuser

# 5. Run
python manage.py runserver
```

Open <http://127.0.0.1:8000>. Emails (password resets) print to the console.

### Optional: edge in front of Django

```powershell
Set-Location frontend
npm install
npm run dev          # http://localhost:8787 -> proxies to 127.0.0.1:8000
```

`npm run sync:static` copies `staticfiles/` (preferred) or `static/` into
`frontend/public/static/`, which is what the edge serves. The script reads those
folders from the sibling `backend/` directory.

---

## Configuration

All configuration is environment driven (`.env` is loaded automatically).

| Variable | Default | Purpose |
| --- | --- | --- |
| `DJANGO_SETTINGS_MODULE` | `config.settings.dev` | `dev`, `prod`, `test` |
| `DJANGO_SECRET_KEY` | insecure dev key | **Required** in prod (fails fast) |
| `DJANGO_DEBUG` | `false` | Debug mode |
| `DJANGO_ALLOWED_HOSTS` | localhost only | Comma separated hosts |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | — | Public origins (worker domain) |
| `DATABASE_URL` | SQLite | Neon/Postgres connection string |
| `DB_CONN_MAX_AGE` | `0` | Persistent DB connections |
| `DB_DISABLE_SERVER_SIDE_CURSORS` | `false` | Set `true` for Neon pooled endpoints |
| `REDIS_URL` | unset → LocMem | `rediss://...` for Upstash |
| `EMAIL_*`, `DJANGO_DEFAULT_FROM_EMAIL` | console backend | SMTP for real password reset mail |
| `CLOUDINARY_URL` / `CLOUDINARY_*` | unset → local FS | Media storage |
| `DJANGO_MEDIA_STORAGE` | `auto` | `auto`, `cloudinary`, or `local` |
| `DJANGO_STATIC_URL` | `/static/` | Point at the Worker in production |
| `LOGIN_MAX_ATTEMPTS` / `LOGIN_LOCKOUT_SECONDS` | `8` / `900` | Login throttle |
| `AVATAR_MAX_UPLOAD_SIZE` | `5242880` | Avatar upload limit |
| `CV_MAX_PER_USER` | `50` | Saved CVs per account |
| `CV_PHOTO_MAX_UPLOAD_SIZE` | `5242880` | CV photo upload limit |
| `STRIPE_SECRET_KEY` | unset | Stripe API secret; keep in deployment secrets |
| `STRIPE_WEBHOOK_SECRET` | unset | Signing secret for `/billing/stripe/webhook/` |

Production (`config.settings.prod`) refuses to start with the default secret key
and enables HSTS, secure cookies and SSL redirect (each overridable for
local/compose use).

---

## Admin

- `/admin/` — users, CVs, built-in CV templates, website pages and user activity.
- AI configuration supports a generic OpenAI-compatible provider, Groq, Google Gemini or DeepSeek.
  Choose **Groq** and enter a key starting with `gsk_`, or choose **Google Gemini**
  and enter an API key from Google AI Studio, or choose **DeepSeek** and enter a
  DeepSeek API key. Select a model for the chosen provider.
  Provider keys are masked in admin and stored in the application database;
  restrict database and backup access.
- "Site settings" is a singleton: opening the changelist jumps straight to the
  edit form, and deletion is disabled.
- Changes invalidate the cache immediately; no restart needed.
- CV templates can be renamed, described or disabled. Adding a new visual
  layout still requires a code change. Built-ins include Europass classic,
  Modern sidebar, Minimal / ATS, Corporate and Two column; each CV can be
  switched between active templates and styled with its own colors and font.
- Executive, Creative and Portfolio are Premium layouts. Active paid
  subscriptions also unlock AI summaries, suggestions, cover letters and ATS
  checks; free templates, editing and PDF downloads remain free.
- Premium Monthly and Premium Annual plans are seeded inactive with no price.
  Set each plan's currency and amount (minor units) in admin, then activate it.
- Stripe Checkout handles payments; signed webhooks control access, and the
  Stripe customer portal lets subscribers manage billing and cancellation.
- Activity records account signups/sign-ins and CV creation, edits, deletion,
  duplication and exports. They do not store IP addresses or CV text.

---

## Billing setup

1. Add `STRIPE_SECRET_KEY` and `STRIPE_WEBHOOK_SECRET` to the backend's
   deployment environment; never put live keys in source control.
2. In `/admin/`, set prices and currency for Premium Monthly and Premium Annual,
   then activate those plans. Prices use Stripe's minor units (for example,
   `499` means EUR 4.99).
3. Configure the Stripe customer portal to allow subscription cancellation and
   billing updates.
4. Register `https://<your-domain>/billing/stripe/webhook/` in Stripe and enable
   `checkout.session.completed`, `customer.subscription.created`,
   `customer.subscription.updated`, `customer.subscription.deleted`,
   `invoice.paid` and `invoice.payment_failed`.
5. Test Checkout and webhook delivery with Stripe test-mode keys before using
   live credentials. Premium access is granted only after a verified webhook;
   the return page alone never activates a subscription.

The webhook stores event identifiers for idempotent processing and verifies
Stripe signatures. Card details are entered at Stripe and are not stored by
this application.

---

## Tests

```powershell
python manage.py test --settings=config.settings.test
```

Coverage: signup (plain + HTMX + duplicate email + closed registration), login
+ throttle lockout, logout, profile update and completion, password change,
password reset email branding and full reset flow, invalid reset links,
`SiteSettings` singleton/cache/rendering, maintenance mode, health endpoint,
the Cloudinary storage helpers, the CV library (model completion + ordering,
create/limit, list search/sort/HTMX partials, editor validation, delete, duplicate
suffixes, cross-user 404 isolation and dashboard aggregates), and Module 3:
personal details (plain + HTMX, validation, photo size, owner prefill), add/edit/
delete for all eight sections (plain + HTMX + standalone no-JS page), unknown
section 404s, ownership isolation, preview rendering and the section-aware
completion score. Billing tests cover Checkout session creation, Stripe webhook
signature validation/idempotency and event ordering, subscription access,
Premium template restrictions, and paid AI gates.

---

## Deployment

### 1. Neon Postgres + Redis

Create a Neon database (Vercel Marketplace integration is easiest) and an Upstash
Redis database. Set `DATABASE_URL` and `REDIS_URL` on the Django host. For Neon's
pooled endpoint also set `DB_DISABLE_SERVER_SIDE_CURSORS=true`.

### 2. Django on Vercel

The repo includes `.python-version` (Python 3.13), `vercel.json` and
`api/index.py` (WSGI entrypoint). Vercel detects the Python runtime from the
entrypoint. The build collects assets into `staticfiles/`, configured as the
Vercel output directory. Import the project, then set these environment
variables for Production/Preview:

```
DJANGO_SETTINGS_MODULE=config.settings.prod
DJANGO_SECRET_KEY=<long random>
DJANGO_ALLOWED_HOSTS=cvbuilder-coral.vercel.app,cvbuilder-frontend.designpointjbd.workers.dev
DJANGO_CSRF_TRUSTED_ORIGINS=https://cvbuilder-coral.vercel.app,https://cvbuilder-frontend.designpointjbd.workers.dev
DJANGO_STATIC_URL=https://cvbuilder-frontend.designpointjbd.workers.dev/static/
DATABASE_URL=postgresql://...
REDIS_URL=rediss://...
DJANGO_DEFAULT_FROM_EMAIL=...
EMAIL_HOST=...
DJANGO_USE_X_FORWARDED_HOST=true
```

Run migrations once from the deploy environment:

```powershell
vercel env pull .env.production.local
python manage.py migrate --settings=config.settings.prod
python manage.py createsuperuser --settings=config.settings.prod
```

> **PDF note:** Direct PDF downloads use WeasyPrint and are available in the
> Docker image (which includes Pango/Cairo). Vercel does not include those
> native libraries; there, use the print page's **Print / Save as PDF** option.

### 3. Cloudflare Worker

```powershell
Set-Location frontend
npm install
npm run sync:static                     # copy staticfiles/ into public/static
npm run deploy
```

Then:

- `DJANGO_STATIC_URL` is set to `https://cvbuilder-frontend.designpointjbd.workers.dev/static/`.
- Add the Worker domain to `DJANGO_CSRF_TRUSTED_ORIGINS` and
  `DJANGO_ALLOWED_HOSTS`; both deployed domains are included in the example above.
- Attach your custom domain to the Worker, not to Vercel, so all HTML and static
  traffic goes through the edge.

Edge behaviour:

- `/static/*` served from the asset bundle with long-lived cache headers.
- All other requests proxied to Django with method, body, cookies and headers
  preserved; redirect `Location` headers are rewritten to the public host.
- `cf-connecting-ip` is forwarded so Django throttling sees real client IPs.
- `/__edge/health` returns a tiny JSON status for the edge itself.

### 4. Docker (production with PDF support)

```powershell
docker build -t cvbuilder .
docker compose up --build
docker compose exec web python manage.py createsuperuser
```

The image installs WeasyPrint's system dependencies, collects static files at
build time and runs Gunicorn with a `/healthz` health check.

---

## Project layout

```
backend/                Django backend repository
  config/               settings (base/dev/prod/test), urls, wsgi, asgi
  apps/                 accounts, core, CV builder and billing
  templates/            pages, forms and partials
  static/               CSS/JS/SVG + vendored Bootstrap and HTMX
  api/index.py           Vercel WSGI entrypoint
frontend/               Cloudflare Worker repository + static bundle
  src/                  Worker proxy
  public/static/        bundled assets served at /static/
  scripts/              static asset sync
Dockerfile              Gunicorn + WeasyPrint image (inside backend/)
docker-compose.yml      Django + Postgres + Redis (inside backend/)
```

---

## Security notes

- CSRF on every form; logout is POST-only.
- Passwords validated with Django's validators (10 character minimum).
- Login throttling backed by the cache (Redis in production).
- `SECRET_KEY` is required in production; HSTS, SSL redirect and secure cookies
  are on by default.
- Maintenance mode is a 503, keeps staff and health checks available, and sends
  `Retry-After`.
- Uploads are size-limited and served from Cloudinary (or local media in dev).

## Roadmap

1. Language variants, sharing links and recruiter-facing review pages.
2. Drag-to-reorder sections and per-section visibility toggles.
