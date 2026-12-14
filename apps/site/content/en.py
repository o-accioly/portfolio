"""English copy: the source language. `pt_br.py` and `es.py` mirror this structure key by key
(`apps/site/tests/test_content.py` fails when they drift)."""

CONTENT = {
    "meta": {
        "title": "Gabriel Accioly (oAccioly) · Full-stack software engineer",
        "description": "Gabriel Accioly (oAccioly) is a full-stack, Forward Deployed software engineer. "
        "Live products like Diapasão, Kaya Doc and ZipZap, built and run end to end.",
        "job_title": "Full-stack software engineer",
        "og_locale": "en_US",
        "person_title": "Gabriel Accioly (oAccioly) · Who he is, career and contact",
        "person_description": "Gabriel Accioly (oAccioly), software engineer in Rio de Janeiro since 2017: founder of Diapasão, "
        "developer at Kaya Mind and owner of oAccioly Faz.",
        "projects_title": "Gabriel Accioly's projects · SaaS, AI, data and integrations",
        "projects_description": "Products Gabriel Accioly built and runs: Diapasão, Kaya Doc, Kaya Board, "
        "Kaya Education, Sabo, ZipZap, Desbravador and more, with real screens.",
        "stack_title": "Gabriel Accioly's technologies · Python, Django, AI, Docker",
        "stack_description": "Technologies Gabriel Accioly uses and where each runs: Python, Django, PostgreSQL, "
        "HTMX, AI agents, Docker, WhatsApp, payments and invoicing.",
        "project_title": "{name}: {kind} · A project by Gabriel Accioly",
        "project_description": "{tagline} Gabriel Accioly's role: {role}.",
    },
    "nav": {
        "skip": "Skip to content",
        "label": "Sections",
        "footer": "Site map",
        "projects": "Projects",
        "skills": "Skills",
        "process": "Process",
        "journey": "Journey",
        "contact": "Contact",
        "language": "Language",
        "home": "Home",
        "about": "About",
        "stack": "Technologies",
        "breadcrumb": "You are here",
    },
    "theme": {"label": "Studio lights", "auto": "Auto", "light": "On", "dark": "Dimmed"},
    "hero": {
        "title": "From problem to production.",
        "name": "Gabriel Accioly",
        "role": "Full-stack software engineer with a Forward Deployed profile.",
        "lead": "I go into the operation, build the system and put it in production: discovery, architecture, "
        "code, integrations, hosting and support. I've covered the whole path since 2017.",
        "audiences": [
            {
                "label": "Job",
                "text": "Forward Deployed Engineer or senior full-stack, for teams that need a product in production.",
            },
            {
                "label": "Project",
                "text": "A custom system for your business, from diagnosis to support after launch.",
            },
        ],
        "open": "Open {name}",
        "contact": "Get in touch",
        "about": "About me",
        "monitor": "Monitor",
        "tape": "Projects on the monitor",
        "on_stage": "On stage",
        "no_page": "no public page",
    },
    "devices": {
        "label": "Screen size",
        "ultrawide": "Ultrawide",
        "desktop": "Desktop",
        "laptop": "Laptop",
        "tablet": "Tablet",
        "phone": "Phone",
    },
    "projects": {
        "phone_previews": "Phone animations",
        "title": "Projects",
        "lead": "See what each product does and explore its screens and architecture.",
        "open": "Open project",
        "live": "See it live",
        "repo": "View repository",
        "since": "since {year}",
        "illustration": "Illustration. This product has no public page.",
        "all": "All projects, in detail",
        "page_title": "Projects.",
        "page_lead": "{count} products, each with the problem, what I built, where it runs and the real screens. "
        "The live ones have a link; the private ones are shown running with demonstration data.",
        "stack": "Technologies",
        "screens_count": "{count} screens captured",
    },
    "skills": {
        "title": "What goes into each mix.",
        "lead": "Each row is a technology and each column is a product: a lit lamp shows where it was used. Solo "
        "a product to see only its mix.",
        "solo": "Solo a product",
        "all": "All",
        "used_in": "{count} of {total} products",
    },
    "services": {
        "title": "What I do.",
        "lead": "Six buses on the same desk. Each one is already live in some product on this page.",
        "seen_in": "Live in",
        "more": "See all technologies",
    },
    "about": {
        "activity_title": "Contributions on GitHub",
        "activity_description": "Each square is one day. Brighter greens mark days with more contributions.",
        "activity_image": "Open full-size calendar",
        "activity_alt": "Calendar of daily GitHub contributions over one year",
        "activity_link": "View activity on GitHub",
        "bio": "{name} is a full-stack software engineer with a Forward Deployed profile, from {city}, Brazil, who signs "
        "as {alias}. He has been programming since {since}, founded Diapasão, builds the products of Kaya Mind "
        "(Kaya Doc, Kaya Education, Kaya Board and Sabo) and takes on projects through {brand}, his company.",
        "lead": "Software engineer in Rio de Janeiro. I've been programming since 2017 and I take products from "
        "zero to production, on my own or inside lean teams.",
        "teaser_title": "One person, every instrument.",
        "teaser": "I'm Gabriel Accioly. I've been programming since 2017, I founded Diapasão, I build Kaya "
        "Mind's products and I take on projects through oAccioly Faz, my company.",
        "more": "More about me",
        "story_title": "The story.",
        "story": [
            "I started as a freelancer in January 2017, writing Django applications, data scrapers, ETL and "
            "Python automations. Since then I've worked with several tracks playing at once: my own product, "
            "a company and clients.",
            "Between 2021 and 2026 I automated solar financing across several banks at Volt-x, by B2W Energia "
            "Solar. Since June 2022 I've been a data scientist and Django developer at Kaya Mind, full-time and "
            "remote: I'm responsible for the architecture and development of Kaya Doc (about 4,000 registered "
            "users), Kaya Education, the per-brand analytics environments and Sabo, the market analyst agent.",
            "In March 2025 I joined Duetto Musical, an instrument store, to build the online store, the "
            "automated customer service and the integration with its management system. What worked there "
            "became Diapasão, the retail SaaS I founded in June 2025.",
            "I use AI agents (Claude Code and Codex) as part of how I build, with tests, security review and "
            "browser validation holding up the quality. The code for this site is public, along with the rules "
            "the agents follow.",
        ],
        "fde_title": "What a Forward Deployed Engineer is.",
        "fde": [
            "The engineer who works inside the client's operation: sits with the people who use the system, "
            "understands the work and delivers software running in production, with no gap between who asks "
            "and who builds.",
            "It's what I do on every project on this page. Diapasão was born at the counter of an instrument "
            "store; Sabo, from the queue of market questions waiting for an analyst; Desbravador, from "
            "extractors that broke every time the source site changed.",
        ],
        "company_title": "oAccioly Faz.",
        "company": "oAccioly Faz is my company, and it's through it that I take on projects. The name says what "
        "I do: discovery, architecture, code, integrations, deployment and support.",
        "portrait_alt": "Portrait of {name}",
        "facts_title": "Fact sheet",
        "facts": [
            ["Name", "Gabriel Accioly"],
            ["Goes by", "oAccioly"],
            ["Based in", "Rio de Janeiro, Brazil"],
            ["Programming since", "2017"],
            ["Education", "Technologist degree in Data Science"],
            ["Today", "Founder of Diapasão and developer at Kaya Mind"],
            ["Company", "oAccioly Faz"],
        ],
        "teaching": "Before that, I taught game development at Microcamp (2019 to 2020).",
        "faq_title": "Frequently asked questions.",
        "faq": [
            {
                "q": "Who is Gabriel Accioly?",
                "a": "Gabriel Accioly is a Brazilian software engineer from Rio de Janeiro with a Forward "
                "Deployed profile. He has been programming since 2017, founded Diapasão and builds Kaya Mind's "
                "products.",
            },
            {
                "q": "What is oAccioly Faz?",
                "a": "It's Gabriel Accioly's company (OACCIOLY FAZ LTDA, Pouso Alegre, MG), through which he takes "
                "on projects. oAccioly is the name he goes by on LinkedIn and GitHub.",
            },
            {
                "q": "What kind of projects does he take on?",
                "a": "Custom web systems and multi-tenant SaaS, data extraction and engineering, AI agents wired "
                "to business data, integrations (WhatsApp, payments, invoicing, Mercado Livre, digital "
                "signature) and the hosting and support of all of it.",
            },
            {
                "q": "Which technologies does he work with?",
                "a": "Python and Django at the core, with PostgreSQL, Redis, Celery, HTMX, Alpine.js and Tailwind. "
                "Also PHP with Symfony, Node.js, Go, FastAPI and Next.js when the project calls for it. In AI, "
                "Claude Agent SDK, MCP, Claude Code and Codex; in infrastructure, Docker, Linux, Dokploy and CI/CD.",
            },
            {
                "q": "Does he work remotely?",
                "a": "Yes. At Kaya Mind he has worked full-time and remotely since 2022.",
            },
            {
                "q": "How can I reach him?",
                "a": "Through LinkedIn (linkedin.com/in/oaccioly) or GitHub (github.com/o-accioly), for a job "
                "or for a project.",
            },
        ],
    },
    "stack": {
        "title": "Technologies.",
        "lead": "What I use, where it's already live and why. Python and Django at the core; the rest comes in "
        "when the problem calls for it.",
        "ai_title": "How I use AI to build.",
        "ai": [
            "I work with coding agents (Claude Code and Codex) from the first line: they write, and I decide "
            "the architecture, review, test and validate in the browser. Tests, security review and CI hold up "
            "the quality.",
            "Each repository has its own rules written for the agents, in a CLAUDE.md and in per-folder rules. "
            "This site's repository is public: you can read how the work is run.",
            "In the products, AI has clear limits. In Desbravador, the agent creates and fixes the extractor, "
            "but never runs in production. In Diapasão, the assistant asks for confirmation before any "
            "sensitive operation. In Sabo, the database only accepts reads.",
        ],
        "repo": "Read this site's code",
        "method": "How I work with agents",
        "count": "{count} technologies",
    },
    "process": {
        "title": "How a problem becomes a system in production.",
        "lead": "The same path on every project, from the first conversation to support after launch.",
        "input": "Input",
        "output": "Output",
        "steps": [
            {
                "stage": "Operation",
                "title": "I sit with the people who run it.",
                "body": "I start at the counter, in the doctor's office or in the team's spreadsheet. "
                "Diapasão was born from the daily problems of a musical instrument store.",
            },
            {
                "stage": "Discovery",
                "title": "I separate the request from the problem.",
                "body": "The request was to integrate ERP and e-commerce. The problem was duplicate product "
                "records and stock out of sync.",
            },
            {
                "stage": "Architecture",
                "title": "I design for the second customer.",
                "body": "Multi-tenancy, permissions and data isolation go in on day one, with a test that "
                "proves the isolation.",
            },
            {
                "stage": "Build",
                "title": "I write, test and review.",
                "body": "Python and Django at the core. Agents like Claude Code and Codex speed things up. "
                "Tests, security review and in-browser validation hold the quality.",
            },
            {
                "stage": "Integrations",
                "title": "I plug into what the business already uses.",
                "body": "Payments, invoicing, digital signatures, WhatsApp, Mercado Livre, Power BI and n8n.",
            },
            {
                "stage": "Production",
                "title": "I ship it and I stay.",
                "body": "Docker and Linux on a self-owned server or a deploy panel, with CI/CD and support. "
                "The product evolves with real use.",
            },
        ],
    },
    "journey": {
        "title": "In the session since 2017.",
        "lead": "Several tracks playing at once: that's how I've worked from the start.",
        "now": "now",
        "education": "Associate degree (technologist) in Data Science, Cruzeiro do Sul Virtual (2020 to 2022)",
    },
    "contact": {
        "title": "Got a problem to put into production?",
        "lead": "A job or a project: reach out and I'll tell you how I'd solve it.",
        "linkedin": "Talk on LinkedIn",
        "github": "See my GitHub",
        "email": "Write me an email",
        "tone": "A, 440 Hz",
        "tone_hint": "The reference note of a tuning fork.",
    },
    "detail": {
        "back": "Back to the console",
        "problem": "The problem",
        "built": "What I built",
        "runs": "Where it runs",
        "facts": "Spec sheet",
        "architecture": "Architecture",
        "related": "Related projects",
        "explore_demo": "Explore the demo",
        "explore_screens": "View screens",
        "layers_lead": "Expand a layer to see how its technologies work together.",
        "inside": "Inside.",
        "inside_lead": "The product in use, recorded on its public pages or in a demonstration environment with fictional data.",
        "previous": "Previous",
        "next": "Next",
        "stack": "Technologies",
        "cycle": "Monitor motion",
        "reel": "Screen motion",
        "recording": "Recording motion",
        "no_shots": "This product has no public page. The monitor shows an illustration of what it does.",
        "inside_pending": "This product's internal screens sit behind a login and are not shown here.",
        "demo_screens": "The internal screens use fictional demo data.",
        "highlights": "Highlights",
        "screens": "The screens.",
        "screens_lead": "Choose a device to open its full-size capture.",
        "full_page": "See the whole page",
        "visit": "Visit {host}",
    },
    "brand": {
        "makes": [
            "discovery.",
            "architecture.",
            "code.",
            "integrations.",
            "deploys.",
            "support.",
            "from problem to production.",
        ],
        "hint": "oAccioly Faz is my company. In Portuguese it also reads “Accioly does it”.",
    },
    "footer": {
        "built": "Built with Django and Tailwind CSS.",
        "source": "Open source on GitHub",
        "location": "Rio de Janeiro, Brazil",
    },
    "errors": {
        "not_found_title": "That track isn't in the session.",
        "not_found_body": "The address doesn't exist or has moved.",
    },
}
