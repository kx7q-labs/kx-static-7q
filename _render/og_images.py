#!/usr/bin/env python3
"""Per-page Open Graph images (1200x630 JPEG) for every public page.

Facts come only from the page's own built HTML (breadcrumb, badge, H1, the
Overview / Important Dates tables, listing cards). Images are NOT committed to
main: they live in the single-commit branch `og-images`, served at /og/<file>
by a rewrite in vercel.json. A page's meta tags are changed only when its image
exists in that branch, so a failed render never leaves a broken preview.

  python scripts/og_images.py inventory              # CSV only
  python scripts/og_images.py build --publish --inject [--max-render N]   # pipeline
  python scripts/og_images.py build --url URL        # rebuild one page (local, og-out/)
  python scripts/og_images.py build --force --publish --inject            # rebuild all

v2 daily flow (OG-02, 2026-12-25). The daily job cannot push to the public OG repo, so it is split:
  python src/og/og_images.py daily               # post step in kx-build: pages whose card is in the OG
        repo get og:image/twitter:image (straight from GitHub Pages, OG_URL); pages without a card stay on the generic image and are listed in
        og-manifest.json (public, deployed with the site). Never fails the build.
  python _render/og_images.py render-manifest     # workflow inside kx7q-labs/kx-static-7q: reads the live
        og-manifest.json, renders the missing cards, commits them. The next daily build links them.
A page therefore links a card only after the card is in the OG repo (no broken previews).
"""
import argparse, asyncio, base64, csv, datetime, glob, hashlib, html, json, os, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor

from og_template import HTML, ICONS

ROOT = os.environ.get('SITE_ROOT') or os.getcwd()
BASE = "https://www.topsarkarijobs.com"
BRANCH = os.environ.get("OG_BRANCH", "og-images")   # v2: public repo tsj-og uses "main" (GitHub Pages)
TEMPLATE_VERSION = "4"
OUT = os.path.join(ROOT, "og-out")
OG_REPO = os.environ.get("OG_REPO", "kx7q-labs/kx-static-7q")   # public repo + GitHub Pages: the cards
# Cards are linked straight from GitHub Pages (free): Vercel serves no share image (owner, 2026-12-25).
OG_URL = os.environ.get("OG_URL", "https://kx7q-labs.github.io/kx-static-7q")
MANIFEST = "og-manifest.json"
MANIFEST_MAX = 4000
PRUNE_MAX_SHARE = 0.6          # never delete more than this share of the cards in one run            # cards listed per day (the renderer takes them in this order)
IMAGE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,90}\.jpg$")
INVENTORY = os.path.join(OUT, "og-inventory.csv")
ASSETS = os.environ.get("OG_ASSETS") or os.path.join(ROOT, "assets", "og")
MAX_BYTES = 300_000

# type: (pill label, CTA, icon, main colour, accent colour)
NAVY = "#0A37B8"
T = {
    "job_detail": ("Latest Government Job", "VIEW JOB DETAILS", "briefcase", NAVY, "#FFE600"),
    "offline_job_detail": ("Offline Government Job", "VIEW OFFLINE FORM", "file-text", NAVY, "#FF9F1C"),
    "upcoming_job_detail": ("Upcoming Government Job", "VIEW UPCOMING JOB", "calendar", NAVY, "#00B3C6"),
    "result_detail": ("Sarkari Result", "CHECK RESULT", "trophy", "#1646B8", "#F5B800"),
    "admit_card_detail": ("Admit Card Update", "DOWNLOAD ADMIT CARD", "id-card", "#0E7A3A", "#FFE600"),
    "answer_key_detail": ("Answer Key Update", "VIEW ANSWER KEY", "file-check", "#6B21A8", "#FFE600"),
    "admission_detail": ("Admission Update", "VIEW ADMISSION DETAILS", "graduation-cap", "#7A1FA2", "#FFE600"),
    "education_update_detail": ("Education Update", "VIEW UPDATE", "book-open", "#0F8B8D", "#FFE600"),
    "notification_detail": ("Latest Notification", "READ NOTIFICATION", "bell", "#3A3FBF", "#FFE600"),
    "government_scheme_detail": ("Government Scheme / Yojana", "VIEW SCHEME DETAILS", "landmark", "#138808", "#FF9933"),
    "generic_update": ("Latest Update", "VIEW UPDATE", "bell", NAVY, "#FFE600"),
}
for _k, _label, _cta, _icon in (
    ("latest_jobs_listing", "Latest Government Jobs", "VIEW ALL LATEST JOBS", "briefcase"),
    ("result_listing", "Latest Sarkari Results", "VIEW ALL RESULTS", "trophy"),
    ("admit_card_listing", "Latest Admit Cards", "VIEW ALL ADMIT CARDS", "id-card"),
    ("answer_key_listing", "Latest Answer Keys", "VIEW ALL ANSWER KEYS", "file-check"),
    ("admission_listing", "Latest Admissions", "VIEW ALL ADMISSIONS", "graduation-cap"),
    ("offline_form_listing", "Offline Forms", "VIEW ALL OFFLINE FORMS", "file-text"),
    ("upcoming_jobs_listing", "Upcoming Government Jobs", "VIEW UPCOMING JOBS", "calendar"),
    ("latest_notifications_listing", "Latest Notifications", "VIEW NOTIFICATIONS", "bell"),
    ("qualification_directory", "Qualification-wise Jobs", "VIEW BY QUALIFICATION", "graduation-cap"),
    ("qualification_listing", "Jobs by Qualification", "VIEW JOBS", "graduation-cap"),
    ("job_category_directory", "Sarkari Jobs by Category", "VIEW ALL CATEGORIES", "grid"),
    ("job_category_listing", "Category-wise Jobs", "VIEW CATEGORY JOBS", "grid"),
    ("state_directory", "State-wise Government Jobs", "VIEW ALL STATES", "map"),
    ("state_jobs_listing", "State Government Jobs", "VIEW STATE JOBS", "map"),
    ("education_directory", "Education Updates", "VIEW EDUCATION UPDATES", "book-open"),
    ("education_category_listing", "Education Updates", "VIEW ALL UPDATES", "book-open"),
    ("all_jobs_listing", "All Government Jobs", "VIEW ALL JOBS", "briefcase"),
):
    T[_k] = (_label, _cta, _icon, NAVY, "#00A3A3")
for _k, _label, _cta, _icon in (
    ("homepage", "Latest Government Jobs", "OPEN WEBSITE", "briefcase"),
    ("blog_article", "Blog", "READ ARTICLE", "book-open"),
    ("tool_landing_page", "Free Online Tools", "OPEN TOOLS", "grid"),
    ("tool_detail_page", "Free Online Tool", "USE TOOL", "grid"),
    ("generic_page", "Top Sarkari Jobs", "OPEN PAGE", "file-text"),
):
    T[_k] = (_label, _cta, _icon, NAVY, "#FFE600")

T["walkin_detail"] = ("Walk-in Interview", "CHECK DETAILS", "calendar", NAVY, "#FF9F1C")
T["syllabus_detail"] = ("Syllabus / Exam Pattern", "DOWNLOAD SYLLABUS", "book-open", "#3A3FBF", "#FFE600")
T["state_hub_article"] = ("State Government Jobs", "VIEW JOBS", "map", "#0F6E70", "#FFE600")

# Status word each status page must carry in its share title.
STATUS = {"result_detail": "Result", "admit_card_detail": "Admit Card",
          "answer_key_detail": "Answer Key", "admission_detail": "Admission"}

SECTION_TYPES = {
    "latest-jobs": "latest_jobs_listing", "result": "result_listing", "results": "result_listing",
    "admit-card": "admit_card_listing", "answer-key": "answer_key_listing",
    "admission": "admission_listing", "admissions": "admission_listing",
    "offline-form": "offline_form_listing", "upcoming-jobs": "upcoming_jobs_listing",
    "latest-notifications": "latest_notifications_listing", "notifications": "latest_notifications_listing",
}


# ---------------------------------------------------------------- page reading
def clean(s):
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", s)).split())


def path_of(url):
    return url[len(BASE):].strip("/")


def file_of(url):
    p = url[len(BASE):].lstrip("/")
    return os.path.join(ROOT, p + "index.html" if p == "" or p.endswith("/") else p)


def read(url):
    try:
        with open(file_of(url), encoding="utf-8", errors="replace", newline="") as f:
            return f.read()
    except OSError:
        return None


def breadcrumb(page):
    """Longest of the JSON-LD trail and the visible one (some pages carry only one)."""
    trails = [[]]
    for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(block)
        except ValueError:
            continue
        for node in data.get("@graph", [data]) if isinstance(data, dict) else data:
            if isinstance(node, dict) and node.get("@type") == "BreadcrumbList":
                trails.append([e.get("name", "") for e in node.get("itemListElement", [])])
    m = re.search(r'class="(?:breadcrumb|bc)"[^>]*>(.*?)</nav>', page, re.S)
    if m:
        flat = re.sub(r"<[^>]+>", "|", m.group(1)).replace("&rsaquo;", "|").replace("›", "|")
        trails.append([c for c in (clean(p) for p in flat.split("|")) if c])
    return max(trails, key=len)


def h1_of(page):
    m = re.search(r"<h1[^>]*>(.*?)</h1>", page, re.S)
    return clean(m.group(1)) if m else ""


def badge_of(page):
    m = re.search(r'class="badge badge-cat"[^>]*>(.*?)</span>', page, re.S)
    return clean(m.group(1)) if m else ""


def is_detail(url, page):
    """One record per page: /jobs/<slug>/ (three layout generations) or a page with a detail header."""
    parts = path_of(url).split("/")
    return (parts[0] == "jobs" and len(parts) > 1) or 'class="detail-header' in page


def classify(url, page):
    """(type, evidence). CMS signals first (breadcrumb, badge), route last."""
    p = path_of(url)
    parts = p.split("/")
    if is_detail(url, page):
        crumbs = breadcrumb(page)
        cat = (crumbs[1] if len(crumbs) > 2 else "").lower()
        badge = badge_of(page).lower()
        ev = "breadcrumb=%s; badge=%s" % (cat or "-", badge or "-")
        by_cat = {"results": "result_detail", "result": "result_detail", "admit card": "admit_card_detail",
                  "answer key": "answer_key_detail", "upcoming jobs": "upcoming_job_detail",
                  "admissions": "admission_detail", "admission": "admission_detail"}
        h = h1_of(page).lower()
        if re.search(r"\b(govt|government) jobs( vacancy)? 20\d\d\b", h) and not re.search(r"recruitment|\bpost", h):
            return "state_hub_article", ev + "; h1"
        if cat not in by_cat and re.search(r"syllabus|exam pattern", h):
            return "syllabus_detail", ev + "; h1"
        if cat not in by_cat and re.search(r"walk[- ]?in", h):
            return "walkin_detail", ev + "; h1"
        if cat in by_cat:
            return by_cat[cat], ev
        if "scheme" in badge or "yojana" in cat or "scheme" in cat:
            return "government_scheme_detail", ev
        if badge == "offline form" or "offline" in cat:
            return "offline_job_detail", ev
        if cat == "education" or badge == "education" or parts[0] == "education":
            h = h1_of(page).lower()
            adm = re.search(r"admission|counsell?ing", h) and not re.search(r"result|admit card|time ?table|merit", h)
            return ("admission_detail" if adm else "education_update_detail"), ev + "; h1"
        if badge == "update":
            return "notification_detail", ev
        if cat in ("latest jobs", "study wise") or badge == "govt job":
            return "job_detail", ev
        return "generic_update", "UNDETERMINED " + ev
    route = {"": "homepage", "state": "state_directory", "state-jobs": "state_directory",
             "education": "education_directory", "qualification": "qualification_directory",
             "category": "job_category_directory", "category/study": "qualification_directory", "all-jobs": "all_jobs_listing",
             "tools": "tool_landing_page", "blog": "generic_page", "section/all-jobs": "all_jobs_listing"}
    if p in route:
        return route[p], "route"
    head = parts[0]
    if head == "section" and len(parts) > 1:
        return SECTION_TYPES.get(parts[1], "job_category_listing"), "route"
    if head == "qualification" or p.startswith("category/study"):
        return "qualification_listing", "route"
    if head == "category":
        return "job_category_listing", "route"
    if head in ("district", "state", "state-jobs"):
        return "state_jobs_listing", "route"
    if head == "education":
        return "education_category_listing", "route"
    if head == "all-jobs":
        return "all_jobs_listing", "route"
    if head == "tools" or p.endswith(".html") and p.startswith("tools-"):
        return "tool_detail_page", "route"
    if head == "blog":
        return "blog_article", "route"
    return "generic_page", "route"


def rows(page):
    """Label -> value from two-cell table rows of the detail page."""
    out = {}
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", page, re.S):
        cells = [clean(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S)]
        if len(cells) == 2 and cells[0] and cells[1]:
            out.setdefault(cells[0].lower(), cells[1])
    return out


def pick(table, pattern, limit=34):
    for k, v in table.items():
        if re.search(pattern, k) and len(v) <= limit and not re.search(r"notify|soon|available|check|see ", v, re.I):
            return v
    return ""


def as_date(value):
    """date for a value that is exactly one calendar date, else None."""
    v = value.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d %B %Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return datetime.datetime.strptime(v, fmt).date()
        except ValueError:
            pass
    return None


def show_date(value):
    d = as_date(value)
    return d.strftime("%d-%m-%Y") if d else value  # free text stays as written


def today():
    return (datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=5, minutes=30)).date()


def short_title(kind, h1, page):
    """The site's own short share title, with year and status word kept."""
    m = re.search(r'<meta property="og:title" content="([^"]*)"', page)
    t = html.unescape(m.group(1)).split(" | ")[0] if m else ""
    t = re.sub(r"\s*\(\d[\d,]* Posts?\)", "", t).strip()
    if len(h1) <= 60 or len(t) < 15 or t.endswith(("...", "…")):
        return h1
    year = re.search(r"\b20\d\d(?:-\d\d)?\b", h1)
    word = STATUS.get(kind, "")
    if word and word.lower() not in t.lower():
        t += " " + word
    if year and year.group(0) not in t:
        t += " " + year.group(0)
    return t


def fields(url, kind, page):
    h1 = h1_of(page)
    title = h1 or clean((re.search(r"<title>(.*?)</title>", page, re.S) or [0, "Top Sarkari Jobs"])[1])
    if title.lower().startswith("loading"):
        title = clean(re.search(r"<title[^>]*>(.*?)</title>", page, re.S).group(1)).split(" | ")[0]
    # SEO filler at the end of a heading is noise on a share card.
    title = re.sub(r"(?:\s*[-–—:|]\s*|\s+)(?:Quick Overview|Overview|Direct Link)\s*$", "", title, flags=re.I) or title
    d = {"title": title, "banner": "", "chips": [], "checks": [], "items": []}
    if is_detail(url, page):
        if kind == "state_hub_article":
            return d
        t = rows(page)
        total = re.search(r"\bfor (\d[\d,]*) (?:[A-Za-z]+ )?(?:Post|Vacanc)|\b(\d[\d,]*) (?:Posts?|Vacanc)", title)
        total = next((g for g in total.groups() if g), "") if total else ""
        d["title"] = short_title(kind, title, page)
        org = pick(t, r"^organi[sz]ation", 40)
        loc = pick(t, r"^job location|^location", 30)
        if org == loc:  # state name stored as organisation: not an institution
            org = ""
        qual = pick(t, r"qualification", 24)
        if "," in qual:  # a list of alternatives, not one qualification
            qual = ""
        last = pick(t, r"last date (?!pay)|last date for|^last date$|closing date", 24)
        start = pick(t, r"application (begin|start)|^start date|apply start", 24)
        exam = pick(t, r"^exam date", 24)

        def released(value):
            return bool(as_date(value)) and as_date(value) <= today()

        chips = []
        if kind == "result_detail":
            when = pick(t, r"^result (declared )?date|^result$", 24)
            d["banner"] = "Result Declared" if released(when) else ""
            chips = [("Result Date", when), ("Exam Date", exam), ("विभाग", org)]
        elif kind == "admit_card_detail":
            when = pick(t, r"^admit card", 24)
            d["banner"] = "Admit Card Released" if released(when) else ""
            chips = [("Exam Date", exam), ("Admit Card", when), ("विभाग", org)]
        elif kind == "answer_key_detail":
            when = pick(t, r"^answer key", 24)
            word = "Final " if re.search(r"\bfinal\b", title, re.I) else (
                "Provisional " if re.search(r"\bprovisional\b", title, re.I) else "")
            d["banner"] = word + "Answer Key Released" if released(when) else (word + "Answer Key" if word else "")
            chips = [("Exam Date", exam), ("Answer Key Date", when), ("विभाग", org)]
        elif kind == "admission_detail":
            d["banner"] = "Admission Open" if as_date(last) and as_date(last) >= today() else ""
            chips = [("अंतिम तिथि", last), ("Exam Date", exam), ("संस्थान", org)]
        elif kind == "upcoming_job_detail":
            d["banner"] = "%s पद" % total if total else "Notification Soon"
            chips = [("आवेदन शुरू", start), ("योग्यता", qual), ("विभाग", org)]
        elif kind == "education_update_detail":
            chips = [("अंतिम तिथि", last), ("Exam Date", exam), ("संस्थान", org), ("राज्य", loc)]
        else:
            if total:
                d["banner"] = "कुल पद: %s" % total
            elif kind == "walkin_detail":
                d["banner"] = "Walk-in Interview"
            chips = [("अंतिम तिथि", last), ("योग्यता", qual), ("विभाग", org), ("Location", loc)]
            if kind == "offline_job_detail":
                chips.insert(1, ("आवेदन", "Offline"))
        d["chips"] = [["calendar", label, show_date(v)] for label, v in chips if v][:3]
        return d
    page_no = re.search(r"/page-?(\d+)/?$", url)
    if page_no:
        d["title"] += " - Page " + page_no.group(1)
    n = re.search(r'id="catCount"[^>]*>\s*([\d,]+)', page)
    cards = [clean(c) for c in re.findall(r'class="job-card-title"[^>]*>(?:\s*<span class="jc-sn">\d+</span>)?(.*?)</div>', page, re.S)]
    count = n.group(1) if n else (str(len(cards)) if cards else "")
    if count and count != "0" and kind.endswith(("_listing", "_directory")):
        unit = "Updates" if kind.startswith("education") else ("States / UTs" if kind == "state_directory" else (
            "Jobs" if "job" in kind or kind.startswith(("qualification", "offline")) else "Updates"))
        d["banner"] = count + " " + unit
    if kind.endswith(("_listing", "_directory")):
        d["items"] = [c for c in cards if c][:3]
    if not d["items"]:
        m = re.search(r'<meta name="description" content="([^"]*)"', page)
        if m and not d["banner"]:
            first = re.split(r"(?<=[.!?|।]) ", html.unescape(m.group(1)))[0].strip(" |")
            if len(first) <= 60:
                d["banner"] = first
    return d


# ---------------------------------------------------------------- inventory
def sha(data):
    return hashlib.sha1(data).hexdigest()


def assets():
    man = json.load(open(os.path.join(ASSETS, "presenters", "manifest.json"), encoding="utf-8"))
    # Narrow poses only: wide ones (outstretched hand) look small on the card.
    narrow = {c["id"] for c in man["characters"] if c["width"] <= c["height"] * 1.15}
    pools = {k: [i for i in v if i in narrow] for k, v in man["pools"].items()}
    tmap = man["template_pool_map"]
    return pools, tmap


def presenter(url, kind, pools, tmap):
    pool = pools[tmap.get(kind, tmap["default"])]
    return pool[int(sha(url.encode())[:8], 16) % len(pool)]


def file_sha(path):
    with open(path, "rb") as f:
        return sha(f.read())[:8]


def sitemap_urls():
    urls = set()
    for f in glob.glob(os.path.join(ROOT, "sitemap*.xml")):
        with open(f, encoding="utf-8") as fh:
            urls |= {html.unescape(u.strip()) for u in re.findall(r"<loc>([^<]+)</loc>", fh.read())}
    return {u for u in urls if u.startswith(BASE + "/") and not u.endswith(".xml")}


def public(page, noindex=False):
    if not page or re.search(r'http-equiv="refresh"', page):
        return False
    return noindex or not re.search(r'name="robots"[^>]*noindex', page)


def indexable(page):
    return public(page) is True


def collect(only=None, noindex=False):
    """[record] for every public page: sitemap + internal links of non-detail pages.
    noindex=True also takes noindex pages (expired jobs: still shared on WhatsApp)."""
    pools, tmap = assets()
    logo = file_sha(os.path.join(ROOT, "image.webp"))
    ver = {}
    urls = set(only or sitemap_urls())

    def one(url):
        page = read(url)
        if not public(page, noindex):
            return None, ()
        kind, ev = classify(url, page)
        data = fields(url, kind, page)
        who = presenter(url, kind, pools, tmap)
        if who not in ver:
            ver[who] = file_sha(os.path.join(ASSETS, "presenters", who + ".png"))
        key = json.dumps([url, kind, data, TEMPLATE_VERSION, who, ver[who], logo], ensure_ascii=False, sort_keys=True)
        slug = re.sub(r"[^a-z0-9]+", "-", path_of(url).lower()).strip("-")[:70] or "home"
        rec = {"url": url, "type": kind, "evidence": ev, "data": data, "presenter": who,
               "image": "%s-%s.jpg" % (slug, sha(key.encode())[:10]),
               "index": indexable(page),
               "current": re.findall(r'property="og:image" content="(?:%s/og|%s)/([^"]+\.jpg)"' % (re.escape(BASE), re.escape(OG_URL)), page)[:1]}
        links = ()
        if not only and not is_detail(url, page):
            links = {BASE + h for h in re.findall(r'href="(?:%s)?(/[a-z0-9/_-]*/)"' % re.escape(BASE), page)}
        return rec, links

    with ThreadPoolExecutor(16) as ex:
        first = list(ex.map(one, sorted(urls)))
        extra = set().union(*[set(l) for _, l in first]) - urls if first else set()
        first += list(ex.map(one, sorted(extra)))
    return [r for r, _ in first if r]


def write_inventory(records):
    os.makedirs(OUT, exist_ok=True)
    with open(INVENTORY, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["url", "content_type", "template", "evidence", "title", "presenter", "image"])
        for r in sorted(records, key=lambda r: r["url"]):
            layout = "detail" if "_detail" in r["type"] or r["type"] == "generic_update" else (
                "section_grid" if r["data"]["items"] else "hub_cards")
            w.writerow([r["url"], r["type"], layout, r["evidence"], r["data"]["title"], r["presenter"], r["image"]])


# ---------------------------------------------------------------- render
def b64(path, mime):
    with open(path, "rb") as f:
        return "data:%s;base64,%s" % (mime, base64.b64encode(f.read()).decode())


async def render(records, outdir, workers=6):
    """Render records to outdir. Returns {image: [layout problems]}."""
    from playwright.async_api import async_playwright
    os.makedirs(outdir, exist_ok=True)
    font = b64(os.path.join(ASSETS, "fonts", "NotoSansDevanagari-Bold.ttf"), "x").split(",", 1)[1]
    base = HTML.replace("__FONT__", font).replace("<script>", "<script>const ICONS=%s;" % json.dumps(ICONS), 1)
    logo = b64(os.path.join(ROOT, "image.webp"), "image/webp")
    who = {}
    problems, queue = {}, list(records)

    async with async_playwright() as pw:
        try:
            browser = await pw.chromium.launch()
        except Exception:  # runner OS newer than Playwright's builds: use the installed Chrome
            browser = await pw.chromium.launch(channel="chrome")

        async def work():
            page = await browser.new_page(viewport={"width": 1200, "height": 630})
            await page.set_content(base)
            while queue:
                r = queue.pop(0)
                label, cta, icon, main, accent = T[r["type"]]
                name = r["presenter"]
                if name not in who:
                    who[name] = b64(os.path.join(ASSETS, "presenters", name + ".png"), "image/png")
                data = dict(r["data"], label=label, cta=cta, icon=icon, main=main, accent=accent,
                            logo=logo, who=who[name])
                try:
                    bad = await page.evaluate("d=>draw(d)", data)
                    for q in (74, 62, 50):
                        jpg = await page.screenshot(type="jpeg", quality=q)
                        if len(jpg) <= MAX_BYTES:
                            break
                    with open(os.path.join(outdir, r["image"]), "wb") as f:
                        f.write(jpg)
                    if bad:
                        problems[r["image"]] = bad
                except Exception as e:  # one bad page must not stop the run
                    problems[r["image"]] = ["render failed: %s" % str(e)[:120]]

        await asyncio.gather(*[work() for _ in range(workers)])
        await browser.close()
    return problems


# ---------------------------------------------------------------- publish
def git(*args, env=None, stdin=None, check=True):
    p = subprocess.run(["git", "-C", ROOT] + list(args), input=stdin, capture_output=True, env=env)
    if check and p.returncode:
        raise RuntimeError("git %s: %s" % (args[0], p.stderr.decode(errors="replace")[:300]))
    return p.stdout.decode().strip() if p.returncode == 0 else None


def branch_files(remote):
    """(tip commit, {file: blob}) of the published branch; blobs are not downloaded."""
    if git("ls-remote", "--heads", remote, BRANCH) == "":
        return None, {}
    git("fetch", "-q", "--depth=1", "--filter=blob:none", remote, BRANCH)
    tip = git("rev-parse", "FETCH_HEAD")
    listing = git("ls-tree", tip)
    return tip, {l.split("\t")[1]: l.split()[2] for l in listing.splitlines() if l.endswith(".jpg")}


def publish(remote, tip, blobs, wanted, outdir):
    """Replace the branch with one parentless commit holding exactly `wanted`."""
    new = [n for n in wanted if n not in blobs and os.path.isfile(os.path.join(outdir, n))]
    if new:
        paths = "\n".join(os.path.join(outdir, n) for n in new).encode()
        blobs = dict(blobs, **dict(zip(new, git("hash-object", "-w", "--stdin-paths", stdin=paths).split())))
    keep = {n: blobs[n] for n in wanted if n in blobs}
    guard = git("hash-object", "-w", "--stdin", stdin=b'{"git":{"deploymentEnabled":false},"ignoreCommand":"exit 0"}\n')
    entries = dict(keep, **{"vercel.json": guard})
    tree = git("mktree", "--missing", stdin="".join("100644 blob %s\t%s\n" % (entries[n], n) for n in sorted(entries)).encode())
    if tip and tree == git("rev-parse", tip + "^{tree}"):
        return keep
    env = dict(os.environ, GIT_AUTHOR_NAME="og-images", GIT_AUTHOR_EMAIL="actions@github.com",
               GIT_COMMITTER_NAME="og-images", GIT_COMMITTER_EMAIL="actions@github.com")
    commit = git("commit-tree", tree, "-m", "OG images [skip ci]", env=env)
    git("push", "-q", "--force-with-lease=refs/heads/%s:%s" % (BRANCH, tip or ""), remote,
        "%s:refs/heads/%s" % (commit, BRANCH))
    return keep


# ---------------------------------------------------------------- meta tags
def share_text(record):
    """(status word, description) for status pages, from the fields on the card."""
    kind, data = record["type"], record["data"]
    word = STATUS.get(kind)
    if not word:
        return "", ""
    facts = {c[1]: c[2] for c in data["chips"]}
    name = re.sub(r"\s+", " ", re.sub(re.escape(word), "", data["title"], flags=re.I)).strip(" -–:,")
    state = data["banner"]
    text = "%s: %s." % (name, state if state else word + " update")
    for label, shown in (("Result Date", "Result date"), ("Exam Date", "Exam date"),
                         ("Answer Key Date", "Answer key date"), ("अंतिम तिथि", "Last date")):
        if label in facts:
            text += " %s %s." % (shown, facts[label])
    return word, text + " Full details on Top Sarkari Jobs."


def inject(record, page):
    """Return page with share tags pointing at this record's image."""
    end = page.find("</head>")
    if end < 0:
        return page
    head, rest = page[:end], page[end:]
    cur = re.search(r'<meta property="og:image" content="([^"]*)"', head)
    # A hand-made cover (blog posts) stays as it is.
    if record["type"] == "blog_article" and cur and "/blog/" in cur.group(1):
        return page
    img = "%s/%s" % (OG_URL, record["image"])
    nl = "\r\n" if "\r\n" in head else "\n"

    def found(attr, name):
        """The whole tag, whatever its attribute order or quoting."""
        part = r"""(?:[^>"']|"[^"]*"|'[^']*')"""
        return re.search(r"""<meta\b%s*?\s%s\s*=\s*(["'])%s\1%s*>""" % (part, attr, re.escape(name), part), head)

    def put(attr, name, value, keep=False):
        nonlocal head
        tag = '<meta %s="%s" content="%s"/>' % (attr, name, value)
        m = found(attr, name)
        if not m:
            head += tag + nl
        elif not keep:
            head = head[:m.start()] + tag + head[m.end():]

    title = re.search(r"<title>(.*?)</title>", head, re.S)
    title = html.escape(clean(title.group(1)) if title else record["data"]["title"])
    desc = found("name", "description")
    desc = desc and re.search(r"""\scontent\s*=\s*(["'])(.*?)\1""", desc.group(0), re.S)
    desc = desc.group(2).replace('"', "&quot;") if desc else html.escape(record["data"]["title"])
    if 'rel="canonical"' not in head:
        head += '<link rel="canonical" href="%s"/>%s' % (record["url"], nl)
    for name, value in (("og:type", "website"), ("og:title", title), ("og:description", desc), ("og:url", record["url"])):
        put("property", name, value, keep=True)
    word, text = share_text(record)
    if word:
        for attr, key in (("property", "og:title"), ("name", "twitter:title")):
            m = found(attr, key)
            v = m and re.search(r"""\scontent\s*=\s*(["'])(.*?)\1""", m.group(0), re.S)
            if v and word.lower() not in v.group(2).lower():
                new = v.group(2).split(" | ", 1)
                put(attr, key, " | ".join([new[0] + " " + word] + new[1:]).replace('"', "&quot;"))
        put("property", "og:description", html.escape(text))
        put("name", "twitter:description", html.escape(text))
    if "_detail" in record["type"]:
        put("property", "og:type", "article")
    put("name", "twitter:site", "@topsarkarijobs")
    put("property", "og:image:type", "image/jpeg")
    put("property", "og:image", img)
    put("property", "og:image:width", "1200")
    put("property", "og:image:height", "630")
    put("property", "og:image:alt", html.escape(record["data"]["title"]))
    put("name", "twitter:card", "summary_large_image")
    put("name", "twitter:title", title, keep=True)
    put("name", "twitter:description", desc, keep=True)
    put("name", "twitter:image", img)
    return head + rest


def inject_all(records, available):
    done = 0
    for r in records:
        if r["image"] not in available:
            continue
        page = read(r["url"])
        new = inject(r, page)
        if new != page:
            with open(file_of(r["url"]), "w", encoding="utf-8", errors="replace", newline="") as f:
                f.write(new)
            done += 1
    return done


# ---------------------------------------------------------------- v2 daily flow (OG-02)
def repo_files():
    """{file: bytes} in the public OG repo (one GitHub API call, no token needed). None when unreadable."""
    import urllib.request
    req = urllib.request.Request("https://api.github.com/repos/%s/git/trees/HEAD?recursive=1" % OG_REPO,
                                 headers={"User-Agent": "tsj-og", "Accept": "application/vnd.github+json"})
    if os.environ.get("GITHUB_TOKEN"):
        req.add_header("Authorization", "Bearer " + os.environ["GITHUB_TOKEN"])
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            d = json.load(r)
    except Exception as e:
        print("[og] OG repo file list unavailable:", type(e).__name__)
        return None
    if d.get("truncated"):
        print("[og] OG repo file list truncated")
        return None
    return {x["path"]: x.get("size", 0) for x in d.get("tree", []) if x.get("type") == "blob"}


def page_urls(dirs=("jobs", "education")):
    """URLs of every detail page on disk (noindex ones are not in the sitemap)."""
    out = set()
    for d in dirs:
        for f in glob.glob(os.path.join(ROOT, d, "*", "index.html")):
            out.add("%s/%s/" % (BASE, os.path.relpath(os.path.dirname(f), ROOT).replace(os.sep, "/")))
    return out


CARD_RE = re.compile(r'(<meta\s+(?:property|name)="(?:og:image|twitter:image)"\s+content=")'
                     r'(?:%s/og|%s)/([a-z0-9][a-z0-9-]{0,90}\.jpg)(")' % (re.escape(BASE), re.escape(OG_URL)))
OG_TYPE_JPEG_RE = re.compile(r'(<meta\s+property="og:image:type"\s+content=")image/jpeg(")')
GENERIC_PNG = ("og-jobs.png", "og-study.png", "og-results.png", "og-admit.png", "og-scheme.png")
SKIP_DIRS = {"assets", "data", "content", "node_modules", "og-out"}


def cards_in_use(dry=False):
    """Walk every built page. A noindex (expired) page loses its card: its share image becomes the generic one,
    so the card can be deleted from the OG repo (owner, 2026-12-25). Returns (cards still linked, pages switched)."""
    keep, switched = set(), 0
    for root, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if not d.startswith(".") and d not in SKIP_DIRS]
        for f in files:
            if not f.endswith(".html"):
                continue
            path = os.path.join(root, f)
            with open(path, encoding="utf-8", errors="surrogateescape", newline="") as fh:
                t = fh.read()
            end = t.find("</head>")
            head = t[:end] if end >= 0 else ""
            names = [m.group(2) for m in CARD_RE.finditer(head)]
            if not names:
                continue
            if public(head):        # indexable: its cards stay
                keep.update(names)
                continue
            switched += 1
            if dry:
                continue
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            png = "og-study.png" if rel.startswith("education/") else "og-jobs.png"
            new = CARD_RE.sub(lambda m: m.group(1) + OG_URL + "/" + png + m.group(3), head)
            new = OG_TYPE_JPEG_RE.sub(r"\1image/png\2", new)
            with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as fh:
                fh.write(new + t[end:])
    return keep, switched


def daily(noindex=False, dry=None):
    """Post step: link cards that exist, list the missing ones in og-manifest.json. Returns counts."""
    have = repo_files()
    if have is None:
        return {"skipped": "no OG repo list"}
    records = collect()
    if noindex:
        seen = {r["url"] for r in records}
        records += collect(sorted(page_urls() - seen), noindex=True)
    linked = 0 if dry else inject_all(records, set(have))
    missing = [r for r in records if r["image"] not in have and r["type"] in T and IMAGE_RE.match(r["image"])]
    # indexable first; listings and hubs before detail pages; then by URL for a stable order
    missing.sort(key=lambda r: (not r["index"], "_detail" in r["type"], r["url"]))
    items = [{k: r[k] for k in ("url", "image", "type", "data", "presenter", "index")} for r in missing[:MANIFEST_MAX]]
    keep, switched = cards_in_use(bool(dry))
    # keep = every card a deployed page links (+ the generic PNGs); the OG repo workflow deletes the rest
    with open(dry or os.path.join(ROOT, MANIFEST), "w", encoding="utf-8") as f:
        json.dump({"generated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "template": TEMPLATE_VERSION,
                   "missing": len(missing), "items": items, "keep": sorted(keep | set(GENERIC_PNG))},
                  f, ensure_ascii=False, separators=(",", ":"))
    with_card = sum(1 for r in records if r["image"] in have)
    return {"pages": len(records), "with_card": with_card, "linked_now": linked, "missing": len(missing),
            "cards_in_use": len(keep), "expired_switched": switched,
            "repo_unused": sum(1 for n in have if n.endswith(".jpg") and n not in keep),
            "missing_indexable": sum(1 for r in missing if r["index"]), "repo_files": len(have),
            "repo_mb": sum(have.values()) // 1048576}


def load_manifest(src):
    if re.match(r"https?://", src):
        import urllib.request
        with urllib.request.urlopen(urllib.request.Request(src, headers={"User-Agent": "tsj-og"}), timeout=60) as r:
            return json.load(r)
    with open(src, encoding="utf-8") as f:
        return json.load(f)


def render_manifest(src, out, have_list=None, max_render=1500, budget_mb=960):
    """OG repo workflow: render the manifest's missing cards into `out`, within the Pages size budget.
    Returns the list of new file names."""
    try:
        m = load_manifest(src)
    except Exception as e:   # no manifest on the live site yet (first day) or site down: nothing to do
        print("[og] manifest unavailable:", type(e).__name__, str(e)[:120])
        return []
    render_manifest.last = (m, None)
    if m.get("template") != TEMPLATE_VERSION:
        print("[og] manifest template %s != renderer %s: update _render/ from kx-build src/og" % (m.get("template"), TEMPLATE_VERSION))
        return []
    if have_list:   # lines of `git ls-tree -l HEAD`: "100644 blob <sha> <size>\t<name>"
        have, used = set(), 0
        with open(have_list, encoding="utf-8") as f:
            for line in f:
                if "\t" not in line:
                    continue
                meta, name = line.rstrip("\n").split("\t", 1)
                have.add(name)
                parts = meta.split()
                if len(parts) == 4 and parts[1] == "blob" and parts[3].isdigit():
                    used += int(parts[3])
    else:   # the OG repo itself, from the GitHub API (a sparse checkout has no images on disk)
        files = repo_files()
        if files is None:
            print("[og] OG repo file list unavailable: nothing rendered")
            return []
        have, used = set(files), sum(files.values())
    render_manifest.last = (m, have)
    room = max(0, budget_mb * 1048576 - used)
    todo = [i for i in m.get("items", []) if IMAGE_RE.match(i.get("image", "")) and i["image"] not in have
            and i.get("type") in T and i.get("presenter") and re.fullmatch(r"[a-z]+_\d+", i["presenter"])]
    todo = todo[:min(max_render, room // 110_000)]   # ~92 KB a card, keep a margin
    print("[og] manifest %d items (%d missing in all), OG repo %d MB used, rendering %d"
          % (len(m.get("items", [])), m.get("missing", 0), used // 1048576, len(todo)))
    if not todo:
        return []
    problems = asyncio.run(render(todo, out))
    bad = {n for n, p in problems.items() if p and p[0].startswith("render failed")}
    for n, p in list(problems.items())[:10]:
        print("  ", n, p)
    new = [i["image"] for i in todo if i["image"] not in bad and os.path.isfile(os.path.join(out, i["image"]))]
    print("[og] rendered %d new cards, %d failed" % (len(new), len(bad)))
    return new


def prune_list(m, have, new=()):
    """Cards in the OG repo that no deployed page links any more (expired jobs, replaced cards).
    Safety: no keep list, a tiny keep list, or more than PRUNE_MAX_SHARE of all cards = delete nothing."""
    keep = set(m.get("keep") or [])
    cards = [n for n in have if n.endswith(".jpg") and "/" not in n]
    if len(keep) < 500 or not cards:
        print("[og] prune skipped: keep list has %d names" % len(keep))
        return []
    gone = sorted(n for n in cards if n not in keep and n not in set(new))
    if len(gone) > PRUNE_MAX_SHARE * len(cards):
        print("[og] prune refused: %d of %d cards would go (> %d%%), manifest looks wrong"
              % (len(gone), len(cards), PRUNE_MAX_SHARE * 100))
        return []
    print("[og] prune: %d unused cards of %d" % (len(gone), len(cards)))
    return gone


# ---------------------------------------------------------------- CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["inventory", "build", "daily", "render-manifest"])
    ap.add_argument("--noindex", action="store_true", help="daily: also noindex detail pages (expired jobs)")
    ap.add_argument("--dry-run", metavar="MANIFEST", help="daily: change no page, write the manifest here")
    ap.add_argument("--manifest", default=BASE + "/" + MANIFEST, help="render-manifest: URL or file")
    ap.add_argument("--have", help="render-manifest: `git ls-tree -l HEAD` output (default: GitHub API file list)")
    ap.add_argument("--budget-mb", type=int, default=960, help="render-manifest: stop before the OG repo passes this")
    ap.add_argument("--prune", action="store_true", help="render-manifest: list cards no page links (.og-del.txt)")
    ap.add_argument("--url", action="append", help="only these page URLs")
    ap.add_argument("--force", action="store_true", help="re-render even if the image is published")
    ap.add_argument("--publish", action="store_true", help="push images to the og-images branch")
    ap.add_argument("--inject", action="store_true", help="write meta tags for published images")
    ap.add_argument("--remote", default=os.environ.get("OG_REMOTE", "origin"))   # v2: public OG repo URL
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--max-render", type=int, default=0, help="render at most N new images this run")
    a = ap.parse_args(argv)
    if a.command == "daily":
        try:
            print("[og] daily", json.dumps(daily(a.noindex or bool(os.environ.get("OG_NOINDEX")), a.dry_run)))
        except Exception as e:   # share cards are extra: never stop the site build
            print("[og] daily failed:", type(e).__name__, str(e)[:200])
        return 0
    if a.command == "render-manifest":
        render_manifest.last = (None, None)
        new = render_manifest(a.manifest, a.out, a.have, a.max_render or 1500, a.budget_mb)
        with open(os.path.join(a.out, ".og-new.txt"), "w", encoding="utf-8") as f:
            f.write("".join(n + "\n" for n in new))
        m, have = render_manifest.last
        gone = prune_list(m, have, new) if (a.prune and m and have) else []
        with open(os.path.join(a.out, ".og-del.txt"), "w", encoding="utf-8") as f:
            f.write("".join(n + "\n" for n in gone))
        return 0
    if a.url and a.publish:
        ap.error("--url is a local rebuild; publishing needs the full page list")

    records = collect(a.url)
    if not a.url:
        write_inventory(records)
    kinds = {}
    for r in records:
        kinds[r["type"]] = kinds.get(r["type"], 0) + 1
    print("pages %d, types %d, undetermined %d" % (len(records), len(kinds), kinds.get("generic_update", 0)))
    if a.command == "inventory":
        for k in sorted(kinds, key=kinds.get, reverse=True):
            print("  %-28s %d" % (k, kinds[k]))
        return 0

    tip, blobs = branch_files(a.remote) if (a.publish or a.inject) else (None, {})
    todo = [r for r in records if a.force or (r["image"] not in blobs and not os.path.isfile(os.path.join(a.out, r["image"])))]
    # Listings and hubs first, then the rest: they are shared the most.
    todo.sort(key=lambda r: "_detail" in r["type"])
    if a.max_render:
        todo = todo[:a.max_render]
    problems = asyncio.run(render(todo, a.out)) if todo else {}
    print("rendered %d, layout problems %d" % (len(todo), len(problems)))
    for n, p in list(problems.items())[:10]:
        print("  ", n, p)
    failed = {n for n, p in problems.items() if p[0].startswith("render failed")}
    # Old image stays one more run: the live HTML points at it until the next deploy.
    wanted = [r["image"] for r in records if r["image"] not in failed]
    wanted += [n for r in records for n in r["current"]]
    if a.force:
        blobs = {n: h for n, h in blobs.items() if n not in {r["image"] for r in todo}}
    available = set(blobs)
    if a.publish:
        available = set(publish(a.remote, tip, blobs, wanted, a.out))
        print("published %d images" % len(available))
    if a.inject:
        print("meta updated in %d pages" % inject_all(records, available))
    return 0


if __name__ == "__main__":
    sys.exit(main())
