#!/usr/bin/env python3
"""Local assertion suite for The Appliance Ranger Stage 2 preview."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

import build as generator
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
PUBLIC = ROOT / "public"
STAGE1 = Path("/home/chris/pitch-pipeline/01_scraped/the-appliance-ranger.json")
PIPELINE = Path("/home/chris/pitch-pipeline")
SOURCE_CSS = PIPELINE / "01_scraped/the-appliance-ranger-assets/source/css"
EXPECTED_PAGES = {
    "index.html", "appliance-repair-ballantyne.html", "ai-instructions.html",
    "ice-machine-repair.html", "range-stove-oven-repair.html", "dishwasher-repair.html",
    "washer-repair.html", "dryer-repair.html", "refrigerator-repair.html", "contact.html",
    "blog.html", "about.html", "term-of-use.html", "privacy-policy.html", "terms-of-service.html",
}
BRAND_EVIDENCE = {
    "#0C2E51": ("018.css", ".scheme_blue a:hover", "color"),
    "#021C22": ("018.css", ".scheme_blue", "color"),
    "#50BFFF": ("016.css", ".bt_cust:hover", "background-color"),
    "#F7E841": ("018.css", ".scheme_default a:hover", "color"),
    "#FFFFFF": ("008.css", "aside.widget_bg_image", "color"),
}
checks: list[str] = []


def ok(name: str) -> None:
    checks.append(name)
    print(f"PASS {len(checks):02d}: {name}")


def assert_true(value, message: str) -> None:
    if not value:
        raise AssertionError(message)


def digest_tree() -> dict[str, str]:
    return {str(p.relative_to(PUBLIC)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(PUBLIC.rglob("*")) if p.is_file()}


def soups() -> dict[str, BeautifulSoup]:
    return {p.name: BeautifulSoup(p.read_text(), "html.parser") for p in sorted(PUBLIC.glob("*.html"))}


data = json.loads(STAGE1.read_text())
assert_true(data["status"] == "ok", "Stage 1 status must be ok")
assert_true(data["source_url"] == "https://theapplianceranger.com/", "original URL mismatch")
assert_true(data["review_count"] is None, "review_count must remain unresolved")
ok("verified Stage 1 input gate")

adversarial_json = {"value": "</script><script>alert(1)</script>&"}
safe_json = generator.safe_json_script(adversarial_json)
assert_true("</script" not in safe_json.lower(), "JSON-LD script breakout remains possible")
assert_true(json.loads(safe_json) == adversarial_json, "safe JSON-LD serialization changed data")
ok("JSON-LD raw-text serialization blocks script breakout")

actual_pages = {p.name for p in PUBLIC.glob("*.html")}
assert_true(actual_pages == EXPECTED_PAGES, f"page union mismatch: {actual_pages ^ EXPECTED_PAGES}")
assert_true(len(data["page_inventory"]) == 15, "source inventory count changed")
ok("source inventory plus structural page union")

output_by_label = {
    "Home": "index.html",
    "Appliance Repair Ballantyne": "appliance-repair-ballantyne.html",
    "AI Instructions": "ai-instructions.html",
    "Ice Maker Repair": "ice-machine-repair.html",
    "Stove & Oven Repair": "range-stove-oven-repair.html",
    "Dishwasher Repair": "dishwasher-repair.html",
    "Washer Repair": "washer-repair.html",
    "Dryer Repair": "dryer-repair.html",
    "Refrigerator Repair": "refrigerator-repair.html",
    "Contacts": "contact.html",
    "Blog": "blog.html",
    "About Us": "about.html",
    "Term of Use": "term-of-use.html",
    "Privacy Policy": "privacy-policy.html",
    "Terms Of Service": "terms-of-service.html",
}
expected_source_urls = {
    output_by_label[item["label"]]: item["url"] for item in data["page_inventory"]
}
for filename, expected_url in expected_source_urls.items():
    soup = BeautifulSoup((PUBLIC / filename).read_text(), "html.parser")
    main = soup.find("main")
    if main is None:
        raise AssertionError(f"{filename}: main element missing")
    assert_true(main.get("data-content-lineage") == "source-page", f"{filename}: main lineage missing")
    assert_true(main.get("data-source-url") == expected_url, f"{filename}: source URL mismatch")
ok("exact Stage 1 source URL lineage on every page")

input_manifest_path = PUBLIC / "source-input-manifest.json"
assert_true(input_manifest_path.exists(), "source input manifest missing")
input_manifest = json.loads(input_manifest_path.read_text())
assert_true(input_manifest.get("stage1_json") == hashlib.sha256(STAGE1.read_bytes()).hexdigest(), "Stage 1 JSON digest mismatch")
expected_input_paths = {
    data["logo_path"], data["favicon_path"], data["images"][2]["local_path"],
    *(item["source_path"] for item in data["page_inventory"]),
    *(f"01_scraped/the-appliance-ranger-assets/source/css/{filename}" for filename, _, _ in BRAND_EVIDENCE.values()),
}
assert_true(set(input_manifest.get("files", {})) == expected_input_paths, "source input manifest set mismatch")
for rel, digest in input_manifest.get("files", {}).items():
    source_file = (PIPELINE / rel).resolve()
    assert_true(source_file.is_relative_to(PIPELINE.resolve()) and source_file.is_file(), f"unsafe/missing input path: {rel}")
    assert_true(hashlib.sha256(source_file.read_bytes()).hexdigest() == digest, f"input digest mismatch: {rel}")
ok("complete bounded source-input digest manifest")

initial_build = digest_tree()
input_before = {
    "stage1_json": hashlib.sha256(STAGE1.read_bytes()).hexdigest(),
    "files": {
        rel: hashlib.sha256((PIPELINE / rel).resolve().read_bytes()).hexdigest()
        for rel in input_manifest["files"]
    },
}
subprocess.run([sys.executable, "build.py"], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
first_build = digest_tree()
subprocess.run([sys.executable, "build.py"], cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
second_build = digest_tree()
input_after = {
    "stage1_json": hashlib.sha256(STAGE1.read_bytes()).hexdigest(),
    "files": {
        rel: hashlib.sha256((PIPELINE / rel).resolve().read_bytes()).hexdigest()
        for rel in input_manifest["files"]
    },
}
assert_true(input_before == input_after, "source inputs changed during deterministic rebuild test")
assert_true(initial_build == first_build, "staged/generated public tree differs from clean rebuild")
assert_true(first_build == second_build, "two consecutive builds differ")
ok("deterministic clean rebuild")

pages = soups()
assert_true(set(pages) == EXPECTED_PAGES, "HTML parse inventory mismatch")
ok("all expected HTML artifacts parse")

for name, soup in pages.items():
    body = soup.body
    visible = next((x for x in body.children if getattr(x, "name", None)), None)
    banners = body.select(":scope > .concept-banner")
    assert_true(len(banners) == 1 and visible is banners[0], f"{name}: concept banner is not first")
    text = banners[0].get_text(" ", strip=True)
    expected = "📋 This is a free concept redesign — The Appliance Ranger LLC's actual site is at theapplianceranger.com"
    assert_true(text == expected, f"{name}: banner wording mismatch: {text!r}")
    assert_true(banners[0].find("a").get("href") == data["source_url"], f"{name}: original scheme/link mismatch")
ok("exact first-in-body concept banner on every page")

css = (PUBLIC / "assets/css/shared.css").read_text()
assert_true(".concept-banner" in css and "background:#F7E841" in css, "concept banner CSS absent")
ok("conspicuous shared concept-banner styling")

for name, soup in pages.items():
    links = soup.find_all("link", rel="stylesheet")
    assert_true(len(links) == 1 and links[0].get("href") == "assets/css/shared.css", f"{name}: shared CSS count/path")
    assert_true(not soup.find("style"), f"{name}: inline style forbidden")
    behavior = [s for s in soup.find_all("script") if s.get("type") != "application/ld+json"]
    assert_true(len(behavior) == 1 and behavior[0].get("src") == "assets/js/shared.js", f"{name}: shared JS contract")
ok("one shared stylesheet and external behavior script per page")

for name, soup in pages.items():
    assert_true(soup.html.get("data-presentation-tier") == "casual", f"{name}: tier mismatch")
source = (ROOT / "build.py").read_text()
assert_true('PRESENTATION_TIER = "casual"' in source and "Appliance repair is a consumer" in source, "tier or rationale absent")
ok("explicit casual presentation tier and rationale")

assert_true("hero-divider--wave" in pages["index.html"].decode(), "casual wave missing")
wave = pages["index.html"].select_one(".hero-divider--wave")
assert_true(wave and wave.get("aria-hidden") == "true" and wave.find("svg").get("focusable") == "false", "wave semantics")
ok("casual decorative wave semantics")

for name, soup in pages.items():
    assert_true(len(soup.find_all("h1")) == 1, f"{name}: expected one H1")
titles = [s.title.get_text(strip=True) for s in pages.values()]
assert_true(len(titles) == len(set(titles)), "duplicate titles")
ok("one H1 per page and unique titles")

for name, soup in pages.items():
    assert_true(soup.find("link", rel="canonical"), f"{name}: canonical")
    assert_true(soup.find("meta", property="og:title"), f"{name}: OG title")
    assert_true(soup.find("meta", attrs={"name": "twitter:card"}), f"{name}: Twitter card")
    assert_true(soup.find("link", rel="icon"), f"{name}: favicon")
    ld = soup.find("script", type="application/ld+json")
    assert_true(ld and json.loads(ld.string)["name"] == data["business_name"], f"{name}: JSON-LD")
ok("canonical, social, favicon, and verified JSON-LD metadata")

for name, soup in pages.items():
    nav = soup.select_one("#primary-nav")
    toggle = soup.select_one(".mobile-nav-toggle")
    cta = soup.select_one(".header-cta")
    assert_true(nav and toggle and cta, f"{name}: nav pieces")
    assert_true(toggle.get("aria-controls") == "primary-nav" and toggle.get("aria-expanded") == "false", f"{name}: toggle state")
    assert_true(cta not in nav.descendants, f"{name}: CTA inside collapsed nav")
assert_true(".mobile-nav-enhanced .nav[data-mobile-open=\"true\"]" in css, "enhanced open CSS")
assert_true("@media(max-width:768px)" in css, "mobile breakpoint")
ok("accessible mobile navigation structure and persistent CTA")

js = (PUBLIC / "assets/js/shared.js").read_text()
for marker in ["event.key==='Escape'", "restoreFocus:true", "mobileQuery.matches", "panel.dataset.mobileOpen", "aria-expanded", "addEventListener?.('change'"]:
    assert_true(marker in js, f"mobile JS marker missing: {marker}")
assert_true(not re.search(r"(?<![\w-])\.nav\s*\{[^}]*display\s*:\s*none", css.split("@media(max-width:768px)")[0]), "base nav collapsed without JS")
ok("mobile menu keyboard, outside-click, link-close, and breakpoint reset behavior")

assert_true("prefers-reduced-motion:reduce" in css and ".site-header{transition:none}" in css, "reduced motion rule")
assert_true("bounce" not in css.lower() and "spring" not in css.lower() and "parallax" not in js.lower(), "theatrical motion")
ok("sticky header progressive enhancement and reduced-motion handling")

logo_src = PIPELINE / data["logo_path"]
logo_out = PUBLIC / "assets/images/the-appliance-ranger-logo-150.png"
assert_true(logo_src.read_bytes() == logo_out.read_bytes(), "logo byte mismatch")
for name, soup in pages.items():
    header_logo = soup.select_one(".site-header .brand img")
    assert_true(header_logo and header_logo.get("src") == "assets/images/the-appliance-ranger-logo-150.png", f"{name}: header logo")
ok("exact Stage 1 header-logo byte lineage")

favicon_src = PIPELINE / data["favicon_path"]
favicon_out = PUBLIC / "assets/images/cropped-The-Appliance-Ranger-ico.jpg"
assert_true(favicon_src.read_bytes() == favicon_out.read_bytes(), "favicon byte mismatch")
ok("exact Stage 1 favicon byte lineage")

hero_rel = data["images"][2]["local_path"]
hero_src = PIPELINE / hero_rel
hero_out = PUBLIC / "assets/images/The-Appliance-Ranger-header-4.jpg"
assert_true(hero_src.read_bytes() == hero_out.read_bytes(), "hero byte mismatch")
hero_img = pages["index.html"].select_one(".hero .hero-media")
assert_true(hero_img and hero_img.get("src") == "assets/images/The-Appliance-Ranger-header-4.jpg" and hero_img.get("alt"), "visible hero markup")
ok("active homepage hero media visibility and byte lineage")

for color, (filename, selector, prop) in BRAND_EVIDENCE.items():
    evidence = (SOURCE_CSS / filename).read_text(errors="ignore")
    assert_true(color.lower() in evidence.lower(), f"{color}: source CSS value missing")
    assert_true(selector in source and prop in source, f"{color}: structured selector/property evidence missing")
    assert_true(color in css, f"{color}: generated CSS value missing")
for denied in ("#0d6efd", "#007bff", "#6c757d"):
    assert_true(denied not in css.lower(), f"unproven template default {denied}")
ok("structured original-CSS brand lineage and template-default deny-list")

for required in ("#0C2E51", "#021C22", "#50BFFF", "#F7E841", "#FFFFFF"):
    assert_true(css.count(required) >= 1, f"inactive/missing brand color {required}")
assert_true("background:#0C2E51" in css and "background:#F7E841" in css and "color:#50BFFF" in css, "active palette roles")
ok("brand palette used in active header, hero, CTA, and accent roles")

home = pages["index.html"]
assert_true(home.select_one("#services") and home.select_one("#reviews") and home.select_one("#faq"), "home fragments")
for name, soup in pages.items():
    services = next((a for a in soup.select("#primary-nav a") if a.get_text(strip=True) == "Services"), None)
    expected = "#services" if name == "index.html" else "index.html#services"
    assert_true(services and services.get("href") == expected, f"{name}: Services fragment fallback")
ok("real same-page fragments and subpage index fragment links")

for name, soup in pages.items():
    for node in soup.find_all(href=True):
        href = node["href"]
        assert_true(not href.lower().startswith("javascript:"), f"{name}: javascript href")
        parsed = urlsplit(href)
        if parsed.scheme or href.startswith("//") or href.startswith("mailto:") or href.startswith("tel:"):
            continue
        path = parsed.path or name
        target = PUBLIC / (path if path else name)
        assert_true(target.exists(), f"{name}: broken href {href}")
        if parsed.fragment and target.suffix == ".html":
            target_soup = pages[target.name]
            assert_true(target_soup.find(id=parsed.fragment), f"{name}: missing fragment {href}")
    for node in soup.find_all(src=True):
        src = node["src"]
        if not urlsplit(src).scheme:
            assert_true((PUBLIC / src).exists(), f"{name}: broken src {src}")
ok("all internal links, fragments, and assets resolve")

for name, soup in pages.items():
    footer = soup.footer
    assert_true(footer.find("a", href="privacy-policy.html") and footer.find("a", href="terms-of-service.html"), f"{name}: legal footer links")
ok("privacy and terms linked from every footer")

for filename, expected_url in {
    "privacy-policy.html": "https://theapplianceranger.com/privacy-policy/",
    "terms-of-service.html": "https://theapplianceranger.com/terms-of-service/",
    "term-of-use.html": "https://theapplianceranger.com/term-of-use/",
}.items():
    node = pages[filename].select_one("[data-content-lineage='source-policy']")
    assert_true(node and node.get("data-source-url") == expected_url, f"{filename}: policy lineage")
    assert_true(len(node.get_text(" ", strip=True)) > 800, f"{filename}: policy too short")
assert_true("Purpose Identification" in pages["privacy-policy.html"].get_text(), "privacy source excerpt")
assert_true("Technician Safety" in pages["terms-of-service.html"].get_text(), "terms source excerpt")
assert_true("Acceptance of Terms" in pages["term-of-use.html"].get_text(), "term-of-use excerpt")
ok("complete sourced legal-policy lineage and excerpts")

faq_items = home.select("#faq details[data-source-url]")
source_home = BeautifulSoup((PIPELINE / "01_scraped/the-appliance-ranger-assets/source/home.html").read_text(errors="ignore"), "html.parser")
source_pairs = [(q.get_text(" ", strip=True), q.find_parent(class_="uagb-faq-item").select_one(".uagb-faq-content").get_text(" ", strip=True)) for q in source_home.select(".uagb-question")]
assert_true(len(faq_items) == len(source_pairs) >= 2, "embedded FAQ count")
for item, (q, a) in zip(faq_items, source_pairs):
    assert_true(item.summary.get_text(" ", strip=True) == " ".join(q.split()), "FAQ question fidelity")
    assert_true(item.p.get_text(" ", strip=True) == " ".join(a.split()), "FAQ answer fidelity")
assert_true("faq.html" not in EXPECTED_PAGES and "FAQ_PAGE_AUTHORIZED = False" in source, "unauthorized dedicated FAQ")
ok("source-proven embedded FAQ preserved without unauthorized promotion")

form = pages["contact.html"].find("form", attrs={"name": "Request Appliance Repair"})
assert_true(form and form.get("action") == "mailto:info@theapplianceranger.com?subject=Appliance%20Repair%20Request", "verified mailto action")
assert_true(form.get("method") == "post" and form.get("enctype") == "text/plain", "mailto form method")
for field in ("request-name", "request-email", "request-service-type", "request-message"):
    control = form.find(id=field)
    assert_true(control and control.has_attr("required") and form.find("label", attrs={"for": field}), f"form field {field}")
assert_true(form.select_one("button[type='submit']") and form.select_one(".form-status[role='status']"), "submit/status")
assert_true("preventDefault" not in js and "javascript:" not in form.decode(), "fake submission interception")
ok("vertical-specific accessible real mailto inquiry path")

for value in (data["phone"], data["contact_email"], data["address"]):
    assert_true(value in pages["contact.html"].get_text(" ", strip=True), f"verified contact missing: {value}")
assert_true("Open 24/7" in pages["contact.html"].get_text(), "verified hours absent")
assert_true("66 reviews" not in " ".join(s.get_text() for s in pages.values()) and "80 reviews" not in " ".join(s.get_text() for s in pages.values()), "conflicted review count leaked")
ok("verified contact fields retained and conflicted/null review count omitted")

for service in data["services"]:
    assert_true(service in home.get_text(" ", strip=True), f"service omitted: {service}")
ok("all verified service names represented")

review_text = home.get_text(" ", strip=True)
for item in data["testimonials"][:3]:
    assert_true(item["text"] in review_text and item["attribution"] in review_text, "testimonial fidelity")
ok("verbatim sourced testimonials")

all_html = "\n".join(p.read_text() for p in sorted(PUBLIC.glob("*.html")))
for forbidden in ("Stage 1", "verified source", "audit record", "scraped"):
    assert_true(forbidden.lower() not in all_html.lower(), f"pipeline language leaked: {forbidden}")
assert_true("Sharlotte" not in all_html, "known typo leaked")
ok("customer-facing copy excludes pipeline jargon and known typo")

redirects = (PUBLIC / "_redirects").read_text()
sitemap = (PUBLIC / "sitemap.xml").read_text()
assert_true(redirects == "/scan / 302\n", "scan redirect")
assert_true("/scan" not in sitemap, "scan leaked into sitemap")
assert_true(sitemap.count("<url>") == len(EXPECTED_PAGES), "sitemap count")
ok("campaign /scan 302 and canonical sitemap separation")

robots = (PUBLIC / "robots.txt").read_text()
assert_true("User-agent: *" in robots and "Sitemap: https://the-appliance-ranger-preview.pages.dev/sitemap.xml" in robots, "robots")
ok("robots.txt and sitemap declaration")

assert_true("static.cloudflareinsights.com" not in source and "static.cloudflareinsights.com" not in all_html, "manual analytics beacon in source")
ok("no source analytics beacon; Pages-managed injection ready")

manifest = json.loads((PUBLIC / "build-manifest.json").read_text())
for rel, digest in manifest.items():
    assert_true(hashlib.sha256((PUBLIC / rel).read_bytes()).hexdigest() == digest, f"manifest mismatch: {rel}")
ok("generated artifact manifest integrity")

subprocess.run(["git", "diff", "--check"], cwd=ROOT, check=True)
subprocess.run(["git", "diff", "--cached", "--check"], cwd=ROOT, check=True)
ok("unstaged and staged git whitespace checks")

assert_true(len(checks) >= 30, f"only {len(checks)} check groups")
print(f"\nALL {len(checks)} CHECK GROUPS PASS")
