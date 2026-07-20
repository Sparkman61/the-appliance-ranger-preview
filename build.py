#!/usr/bin/env python3
"""Deterministic static preview generator for The Appliance Ranger LLC.

All business facts and assets come from the verified Stage 1 package. Appliance repair
is a consumer/local-service vertical, so the explicit presentation tier is casual.
"""
from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlparse

from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
STAGE1 = Path("/home/chris/pitch-pipeline/01_scraped/the-appliance-ranger.json")
PIPELINE = Path("/home/chris/pitch-pipeline")
PUBLIC = ROOT / "public"
PRESENTATION_TIER = "casual"
PRESENTATION_TIER_REASON = "Appliance repair is a consumer local-service vertical where approachable energy is appropriate."
PREVIEW_HOST = "the-appliance-ranger-preview.pages.dev"
FAQ_PAGE_AUTHORIZED = False

SOURCE_PAGE_INVENTORY = {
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
REQUIRED_STRUCTURAL_PAGES = {
    "about.html", "contact.html", "privacy-policy.html", "terms-of-service.html"
}

BRAND_EVIDENCE = {
    "#0C2E51": {"file": "018.css", "selector": ".scheme_blue a:hover", "property": "color", "role": "header and primary surfaces"},
    "#021C22": {"file": "018.css", "selector": ".scheme_blue", "property": "color", "role": "body text and dark surfaces"},
    "#50BFFF": {"file": "016.css", "selector": ".bt_cust:hover", "property": "background-color", "role": "links and secondary accents"},
    "#F7E841": {"file": "018.css", "selector": ".scheme_default a:hover", "property": "color", "role": "primary calls to action"},
    "#FFFFFF": {"file": "008.css", "selector": "aside.widget_bg_image", "property": "color", "role": "light text and surfaces"},
}

PAGE_SOURCE = {
    "appliance-repair-ballantyne.html": "appliance-repair-ballantyne.html",
    "ice-machine-repair.html": "ice-machine-repair.html",
    "range-stove-oven-repair.html": "range-stove-oven-repair.html",
    "dishwasher-repair.html": "dishwasher-repair.html",
    "washer-repair.html": "washer-repair.html",
    "dryer-repair.html": "dryer-repair.html",
    "refrigerator-repair.html": "refrigerator-repair.html",
}
PAGE_TITLES = {
    "appliance-repair-ballantyne.html": "Appliance Repair in Ballantyne, NC",
    "ice-machine-repair.html": "Ice Maker Repair in Charlotte, NC",
    "range-stove-oven-repair.html": "Stove, Oven & Range Repair in Charlotte, NC",
    "dishwasher-repair.html": "Dishwasher Repair in Charlotte, NC",
    "washer-repair.html": "Washing Machine Repair in Charlotte, NC",
    "dryer-repair.html": "Dryer Repair in Charlotte, NC",
    "refrigerator-repair.html": "Refrigerator Repair in Charlotte, NC",
}


def load_stage1() -> dict:
    data = json.loads(STAGE1.read_text())
    required = {
        "status": "ok",
        "source_url": "https://theapplianceranger.com/",
        "business_name": "The Appliance Ranger LLC",
        "contact_email": "info@theapplianceranger.com",
    }
    mismatches = {key: data.get(key) for key, expected in required.items() if data.get(key) != expected}
    if mismatches:
        raise ValueError(f"Stage 1 identity gate failed for: {', '.join(sorted(mismatches))}")
    return data


def stage_path(rel: str) -> Path:
    candidate = (PIPELINE / rel).resolve()
    try:
        candidate.relative_to(PIPELINE.resolve())
    except ValueError as exc:
        raise ValueError(f"Stage 1 path escapes pipeline root: {rel}") from exc
    if not candidate.is_file():
        raise FileNotFoundError(f"Stage 1 input is not a regular file: {rel}")
    return candidate


def postal_address(data: dict) -> dict[str, str]:
    match = re.fullmatch(r"(.+?)\s+(Charlotte)\s+(NC)\s+(\d{5})", data["address"])
    if not match:
        raise ValueError("Stage 1 address does not match the verified Charlotte postal format")
    street, locality, region, postal_code = match.groups()
    return {
        "@type": "PostalAddress",
        "streetAddress": street,
        "addressLocality": locality,
        "addressRegion": region,
        "postalCode": postal_code,
    }


def safe_json_script(value: object) -> str:
    """Serialize JSON without HTML raw-text sequences that can close a script tag."""
    return (json.dumps(value, separators=(",", ":"))
            .replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"))


def clean_text(value: str) -> str:
    return " ".join(value.split())


def extract_blocks(source_name: str, *, limit: int = 80) -> str:
    """Conservatively preserve readable source-page text with no added claims."""
    source = stage_path(f"01_scraped/the-appliance-ranger-assets/source/{source_name}")
    soup = BeautifulSoup(source.read_text(errors="ignore"), "html.parser")
    main = soup.select_one(".post_content") or soup.select_one("article")
    if not main:
        return ""
    out, seen = [], set()
    for node in main.select("h1,h2,h3,p,li"):
        text = clean_text(node.get_text(" ", strip=True))
        if not text or text in seen or text.lower().startswith("home »"):
            continue
        if text in {"Contacts", "About Us", "Privacy Policy", "Terms Of Service"}:
            continue
        if "review" in text.lower() and re.search(r"\b(?:60|66|80)\+?\b", text):
            continue
        seen.add(text)
        tag = node.name if node.name in {"h2", "h3"} else "p"
        if node.name == "h1":
            continue
        out.append(f"<{tag}>{html.escape(text)}</{tag}>")
        if len(out) >= limit:
            break
    return "\n".join(out)


def extract_faq(source_name: str = "home.html") -> list[tuple[str, str]]:
    source = stage_path(f"01_scraped/the-appliance-ranger-assets/source/{source_name}")
    soup = BeautifulSoup(source.read_text(errors="ignore"), "html.parser")
    pairs = []
    for item in soup.select(".uagb-faq-item"):
        q = item.select_one(".uagb-question")
        a = item.select_one(".uagb-faq-content")
        if q and a:
            pairs.append((clean_text(q.get_text(" ", strip=True)), clean_text(a.get_text(" ", strip=True))))
    return pairs


def nav_links(current: str) -> list[tuple[str, str]]:
    home = "#services" if current == "index.html" else "index.html#services"
    return [
        ("Home", "index.html"),
        ("Services", home),
        ("About Us", "about.html"),
        ("Contacts", "contact.html"),
    ]


def mobile_nav(current: str) -> str:
    links = "\n".join(f'<a href="{html.escape(href)}">{html.escape(label)}</a>' for label, href in nav_links(current))
    cta = "#request-service" if current == "contact.html" else "contact.html#request-service"
    return f'''<button class="mobile-nav-toggle" type="button" aria-expanded="false" aria-controls="primary-nav" aria-label="Open navigation menu">
<span class="mobile-nav-toggle__icon" aria-hidden="true"><span></span><span></span><span></span></span></button>
<nav class="nav" id="primary-nav" aria-label="Primary navigation">{links}</nav>
<a class="header-cta" href="{cta}">Request Service</a>'''


def concept_banner(data: dict) -> str:
    return (f'<div class="concept-banner">📋 This is a free concept redesign — '
            f'{html.escape(data["business_name"])}\'s actual site is at '
            f'<a href="{html.escape(data["source_url"])}">theapplianceranger.com</a></div>')


def page_shell(data: dict, *, filename: str, title: str, description: str, body: str) -> str:
    canonical = f"https://{PREVIEW_HOST}/" if filename == "index.html" else f"https://{PREVIEW_HOST}/{filename}"
    hero = "assets/images/The-Appliance-Ranger-header-4.jpg"
    structured = {
        "@context": "https://schema.org",
        "@type": "LocalBusiness",
        "name": data["business_name"],
        "url": data["source_url"],
        "telephone": data["phone"],
        "email": data["contact_email"],
        "address": postal_address(data),
        "image": f"https://{PREVIEW_HOST}/{hero}",
    }
    return f'''<!doctype html>
<html lang="en" data-presentation-tier="{PRESENTATION_TIER}">
<head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)} | The Appliance Ranger</title>
<meta name="description" content="{html.escape(description)}">
<link rel="canonical" href="{canonical}">
<meta property="og:type" content="website"><meta property="og:title" content="{html.escape(title)} | The Appliance Ranger">
<meta property="og:description" content="{html.escape(description)}"><meta property="og:url" content="{canonical}">
<meta property="og:image" content="https://{PREVIEW_HOST}/{hero}">
<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{html.escape(title)} | The Appliance Ranger">
<meta name="twitter:description" content="{html.escape(description)}"><meta name="twitter:image" content="https://{PREVIEW_HOST}/{hero}">
<link rel="icon" href="assets/images/cropped-The-Appliance-Ranger-ico.jpg">
<link rel="stylesheet" href="assets/css/shared.css">
<script type="application/ld+json">{safe_json_script(structured)}</script>
<script src="assets/js/shared.js" defer></script>
</head>
<body>
{concept_banner(data)}
<header class="site-header"><div class="header-inner">
<a class="brand" href="index.html" aria-label="The Appliance Ranger home"><img src="assets/images/the-appliance-ranger-logo-150.png" width="150" height="66" alt="The Appliance Ranger"></a>
{mobile_nav(filename)}
</div></header>
<main data-content-lineage="source-page" data-source-url="{html.escape(next(item['url'] for item in data['page_inventory'] if SOURCE_PAGE_INVENTORY[item['label']] == filename))}">{body}</main>
<footer><div class="footer-grid"><div><img src="assets/images/the-appliance-ranger-logo-150.png" width="150" height="66" alt="The Appliance Ranger"><p>{html.escape(data['address'])}</p></div>
<div><h2>Reach the Ranger</h2><p><a href="tel:+19803995299">{html.escape(data['phone'])}</a><br><a href="mailto:{html.escape(data['contact_email'])}">{html.escape(data['contact_email'])}</a><br>{html.escape(data['hours']['site_display'])}</p></div>
<div><h2>Information</h2><p><a href="about.html">About Us</a><br><a href="contact.html">Contacts</a><br><a href="privacy-policy.html">Privacy Policy</a><br><a href="terms-of-service.html">Terms of Service</a><br><a href="term-of-use.html">Term of Use</a></p></div></div></footer>
</body></html>'''


def request_form(data: dict) -> str:
    services = "".join(f'<option value="{html.escape(s)}">{html.escape(s)}</option>' for s in data["services"])
    recipient = html.escape(data["contact_email"])
    return f'''<section class="form-section" id="request-service"><div class="section-inner narrow">
<p class="eyebrow">Appliance not cooperating?</p><h2>Request Appliance Repair</h2>
<p>This form opens your email app and addresses the request directly to {recipient}. This concept preview does not store your inquiry.</p>
<form class="inquiry-form" name="Request Appliance Repair" action="mailto:{recipient}?subject=Appliance%20Repair%20Request" method="post" enctype="text/plain">
<label for="request-name">Name</label><input id="request-name" name="Name" type="text" required autocomplete="name" maxlength="100">
<label for="request-email">Email</label><input id="request-email" name="Email" type="email" required autocomplete="email" maxlength="254">
<label for="request-phone">Phone</label><input id="request-phone" name="Phone" type="tel" autocomplete="tel" maxlength="30">
<label for="request-service-type">Appliance or service</label><select id="request-service-type" name="Service" required><option value="">Choose a service</option>{services}</select>
<label for="request-message">What is happening?</label><textarea id="request-message" name="Message" required rows="6" maxlength="2000"></textarea>
<button type="submit">Open Email Request</button>
<p class="form-status" role="status">Your email app will let you review and send the request. If it does not open, email <a href="mailto:{recipient}">{recipient}</a> or call <a href="tel:+19803995299">{html.escape(data['phone'])}</a>.</p>
</form></div></section>'''


def home_body(data: dict) -> str:
    hero_src = "assets/images/The-Appliance-Ranger-header-4.jpg"
    services = "".join(f'<li>{html.escape(s)}</li>' for s in data["services"])
    cards = []
    for label, target in SOURCE_PAGE_INVENTORY.items():
        if label in {"Refrigerator Repair", "Ice Maker Repair", "Dishwasher Repair", "Washer Repair", "Dryer Repair", "Stove & Oven Repair", "Appliance Repair Ballantyne"}:
            cards.append(f'<a class="service-card" href="{target}"><strong>{html.escape(label)}</strong><span>Repair information and service details</span></a>')
    reviews = "".join(f'<blockquote><p>“{html.escape(t["text"])}”</p><cite>— {html.escape(t["attribution"])}</cite></blockquote>' for t in data["testimonials"][:3])
    faq = "".join(f'<details data-source-url="{data["source_url"]}"><summary>{html.escape(q)}</summary><p>{html.escape(a)}</p></details>' for q, a in extract_faq())
    return f'''<section class="hero"><img class="hero-media" src="{hero_src}" alt="Daniel of The Appliance Ranger in Charlotte"><div class="hero-overlay"><div class="hero-copy"><p class="eyebrow">Charlotte, North Carolina</p><h1>Appliance Repair in Charlotte, NC</h1><p>Trusted appliance repair for Charlotte and the greater Queen City metro — fast diagnosis, upfront pricing, and repairs done right the first time.</p><div class="hero-actions"><a class="button primary" href="contact.html#request-service">Request Service</a><a class="button secondary" href="tel:+19803995299">Call {html.escape(data['phone'])}</a></div></div></div><div class="hero-divider hero-divider--wave" aria-hidden="true"><svg viewBox="0 0 1440 80" preserveAspectRatio="none" focusable="false"><path d="M0 32 C240 80 480 0 720 32 C960 64 1200 12 1440 40 V80 H0 Z"/></svg></div></section>
<section class="section" id="services"><div class="section-inner"><p class="eyebrow">What we repair</p><h2>Residential Appliance Repair Services</h2><div class="service-grid">{''.join(cards)}</div><ul class="plain-service-list">{services}</ul></div></section>
<section class="section alt" id="why-us"><div class="section-inner split"><div><p class="eyebrow">Honest help</p><h2>Repair advice that puts your home first</h2><p>Every situation is unique. The Appliance Ranger provides real-world advice on whether it makes financial sense to repair an appliance or replace it.</p><p>Repairs use OEM parts and include a 6-month warranty on parts and labor.</p></div><div class="contact-card"><h2>Open when trouble happens</h2><p>{html.escape(data['hours']['site_display'])}</p><p><a class="button primary" href="contact.html#request-service">Request Appliance Repair</a></p></div></div></section>
<section class="section" id="reviews"><div class="section-inner"><p class="eyebrow">Customer experiences</p><h2>What Charlotte homeowners say</h2><div class="review-grid">{reviews}</div></div></section>
<section class="section alt" id="faq"><div class="section-inner narrow"><p class="eyebrow">Quick answers</p><h2>Frequently Asked Questions</h2><div class="faq-list">{faq}</div></div></section>'''


def contact_body(data: dict) -> str:
    return f'''<section class="page-hero"><div class="section-inner"><p class="eyebrow">Reach the Ranger</p><h1>Contact The Appliance Ranger</h1><p>Request appliance repair in Charlotte and the greater Queen City metro.</p></div></section>
<section class="section"><div class="section-inner split"><div><h2>Contact Information</h2><p><strong>Phone</strong><br><a href="tel:+19803995299">{html.escape(data['phone'])}</a></p><p><strong>Email</strong><br><a href="mailto:{html.escape(data['contact_email'])}">{html.escape(data['contact_email'])}</a></p><p><strong>Address</strong><br>{html.escape(data['address'])}</p><p><strong>Hours</strong><br>{html.escape(data['hours']['site_display'])}</p></div><div class="contact-card"><h2>Need help now?</h2><p>Choose the appliance and describe what is happening in the repair request below.</p><a class="button primary" href="#request-service">Start a Repair Request</a></div></div></section>{request_form(data)}'''


def simple_body(title: str, body: str, *, lineage: str | None = None, source_url: str | None = None) -> str:
    attrs = ""
    if lineage:
        attrs += f' data-content-lineage="{lineage}"'
    if source_url:
        attrs += f' data-source-url="{html.escape(source_url)}"'
    return f'<section class="page-hero"><div class="section-inner"><h1>{html.escape(title)}</h1></div></section><article class="section"><div class="section-inner narrow source-content"{attrs}>{body}</div></article>'


def build() -> None:
    data = load_stage1()
    if PUBLIC.exists():
        shutil.rmtree(PUBLIC)
    (PUBLIC / "assets/css").mkdir(parents=True)
    (PUBLIC / "assets/js").mkdir(parents=True)
    (PUBLIC / "assets/images").mkdir(parents=True)

    assets = {
        data["logo_path"]: "the-appliance-ranger-logo-150.png",
        data["favicon_path"]: "cropped-The-Appliance-Ranger-ico.jpg",
        data["images"][2]["local_path"]: "The-Appliance-Ranger-header-4.jpg",
    }
    for rel, name in assets.items():
        shutil.copyfile(stage_path(rel), PUBLIC / "assets/images" / name)

    pages: dict[str, tuple[str, str, str]] = {}
    pages["index.html"] = ("Appliance Repair in Charlotte, NC", "Trusted residential appliance repair in Charlotte, NC and the greater Queen City metro.", home_body(data))
    pages["contact.html"] = ("Contact and Request Appliance Repair", "Contact The Appliance Ranger or open an appliance repair request by email.", contact_body(data))
    about = extract_blocks("about-us.html", limit=30)
    pages["about.html"] = ("About Us", "Meet Daniel Buldyrskii and learn about The Appliance Ranger's approach to appliance repair.", simple_body("About Us", about, lineage="source-page", source_url="https://theapplianceranger.com/about-us/"))
    privacy = extract_blocks("privacy-policy.html", limit=200)
    pages["privacy-policy.html"] = ("Privacy Policy", "The Appliance Ranger privacy policy preserved from the original site.", simple_body("Privacy Policy", privacy, lineage="source-policy", source_url="https://theapplianceranger.com/privacy-policy/"))
    terms = extract_blocks("terms-of-service.html", limit=200)
    pages["terms-of-service.html"] = ("Terms of Service", "The Appliance Ranger terms of service preserved from the original site.", simple_body("Terms of Service", terms, lineage="source-policy", source_url="https://theapplianceranger.com/terms-of-service/"))
    terms_use = extract_blocks("term-of-use.html", limit=200)
    pages["term-of-use.html"] = ("Term of Use", "The Appliance Ranger website terms of use preserved from the original site.", simple_body("Term of Use", terms_use, lineage="source-policy", source_url="https://theapplianceranger.com/term-of-use/"))
    pages["blog.html"] = ("Appliance Repair Resources", "Appliance repair resources from The Appliance Ranger.", simple_body("Appliance Repair Resources", "<p>No articles are currently listed.</p>"))
    ai_body = f'''<h2>Official Business Information</h2><p><strong>Name:</strong> {html.escape(data['business_name'])}</p><p><strong>Type:</strong> Residential appliance repair service</p><p><strong>Location:</strong> Charlotte, NC</p><p><strong>Phone:</strong> {html.escape(data['phone'])}</p><p><strong>Email:</strong> {html.escape(data['contact_email'])}</p><h2>Core Services</h2><ul>{''.join(f'<li>{html.escape(s)}</li>' for s in data['services'])}</ul>'''
    pages["ai-instructions.html"] = ("AI Instructions and Business Information", "Official business and service information for The Appliance Ranger LLC.", simple_body("AI Instructions + Information", ai_body, lineage="source-page", source_url="https://theapplianceranger.com/ai-instructions/"))
    for filename, source in PAGE_SOURCE.items():
        title = PAGE_TITLES[filename]
        body = extract_blocks(source, limit=55)
        expected_source_path = f"01_scraped/the-appliance-ranger-assets/source/{source}"
        source_url = next(item["url"] for item in data["page_inventory"] if item["source_path"] == expected_source_path)
        pages[filename] = (title, f"{title} from The Appliance Ranger.", simple_body(title, body, lineage="source-page", source_url=source_url))

    expected = set(SOURCE_PAGE_INVENTORY.values()) | REQUIRED_STRUCTURAL_PAGES
    if set(pages) != expected:
        raise ValueError(f"Generated page union mismatch: {set(pages) ^ expected}")
    for filename in sorted(pages):
        title, desc, body = pages[filename]
        (PUBLIC / filename).write_text(page_shell(data, filename=filename, title=title, description=desc, body=body))

    (PUBLIC / "assets/css/shared.css").write_text(CSS)
    (PUBLIC / "assets/js/shared.js").write_text(JS)
    (PUBLIC / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: https://{PREVIEW_HOST}/sitemap.xml\n")
    urls = [f"https://{PREVIEW_HOST}/" if p == "index.html" else f"https://{PREVIEW_HOST}/{p}" for p in sorted(pages)]
    (PUBLIC / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/sitemap/0.9">\n' + "\n".join(f"  <url><loc>{u}</loc></url>" for u in urls) + "\n</urlset>\n")
    (PUBLIC / "_redirects").write_text("/scan / 302\n")
    input_paths = {
        data["logo_path"], data["favicon_path"], data["images"][2]["local_path"],
        *(item["source_path"] for item in data["page_inventory"]),
        *(f"01_scraped/the-appliance-ranger-assets/source/css/{item['file']}" for item in BRAND_EVIDENCE.values()),
    }
    input_manifest = {
        "stage1_json": hashlib.sha256(STAGE1.read_bytes()).hexdigest(),
        "files": {rel: hashlib.sha256(stage_path(rel).read_bytes()).hexdigest() for rel in sorted(input_paths)},
    }
    (PUBLIC / "source-input-manifest.json").write_text(json.dumps(input_manifest, indent=2, sort_keys=True) + "\n")
    manifest = {str(p.relative_to(PUBLIC)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(PUBLIC.rglob("*")) if p.is_file()}
    (PUBLIC / "build-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(f"Built {len(pages)} HTML pages and {len(manifest)+1} total artifacts in {PUBLIC}")


CSS = r''':root{--brand-navy:#0C2E51;--brand-teal:#021C22;--brand-blue:#50BFFF;--brand-yellow:#F7E841;--brand-white:#FFFFFF;--surface:#FFFFFF;--ink:#021C22;--muted:#52636b;--radius:18px;--shadow:0 18px 50px rgb(2 28 34 / .14);font-family:Inter,ui-sans-serif,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;color:var(--ink);background:var(--surface)}*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;line-height:1.65;background:#FFFFFF;color:#021C22}img{max-width:100%;height:auto}a{color:#0C2E51;text-underline-offset:.2em}a:hover{color:#50BFFF}a:focus-visible,button:focus-visible,input:focus-visible,select:focus-visible,textarea:focus-visible,summary:focus-visible{outline:3px solid #F7E841;outline-offset:3px}.concept-banner{position:relative;z-index:100;padding:.6rem 1rem;text-align:center;background:#F7E841;color:#021C22;font-weight:700}.concept-banner a{color:#021C22}.site-header{position:sticky;top:0;z-index:50;background:#FFFFFF;border-bottom:1px solid rgb(12 46 81 / .12);transition:box-shadow 180ms ease,background-color 180ms ease}.site-header.is-condensed{box-shadow:0 8px 25px rgb(2 28 34 / .12)}.header-inner{max-width:1180px;margin:auto;min-height:86px;padding:.6rem 1.25rem;display:flex;align-items:center;gap:1.2rem;position:relative}.brand{display:flex;margin-right:auto}.brand img{width:150px;height:66px;object-fit:contain}.nav{display:flex;align-items:center;gap:1.2rem}.nav a{font-weight:750;text-decoration:none}.header-cta,.button{display:inline-flex;min-height:44px;align-items:center;justify-content:center;border-radius:999px;padding:.7rem 1.15rem;font-weight:800;text-decoration:none}.header-cta,.button.primary,.inquiry-form button{background:#F7E841;color:#021C22;border:2px solid #F7E841}.button.secondary{color:#FFFFFF;border:2px solid #FFFFFF}.hero{position:relative;min-height:620px;background:#0C2E51;color:#FFFFFF;overflow:hidden}.hero-media{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}.hero-overlay{position:relative;z-index:2;min-height:620px;display:flex;align-items:center;background:linear-gradient(90deg,rgb(2 28 34 / .94) 0%,rgb(12 46 81 / .72) 48%,rgb(12 46 81 / .10) 100%)}.hero-copy{width:min(650px,90%);margin-left:max(5vw,calc((100vw - 1180px)/2));padding:5rem 1.25rem 7rem}.hero h1{font-size:clamp(2.7rem,6vw,5rem);line-height:1.02;margin:.25rem 0 1rem}.hero p{font-size:1.15rem}.hero-actions{display:flex;flex-wrap:wrap;gap:.8rem;margin-top:1.8rem}.hero-divider{position:absolute;z-index:3;inset:auto 0 0;height:80px}.hero-divider svg{width:100%;height:100%;display:block}.hero-divider path{fill:#FFFFFF}.eyebrow{text-transform:uppercase;letter-spacing:.12em;font-size:.78rem;font-weight:900;color:#50BFFF}.hero .eyebrow{color:#F7E841}.section,.form-section{padding:5rem 1.25rem}.section.alt,.form-section{background:#edf8fe}.section-inner{max-width:1180px;margin:auto}.section-inner.narrow{max-width:820px}.section h2,.form-section h2,.page-hero h1{font-size:clamp(2rem,4vw,3.2rem);line-height:1.12;color:#0C2E51}.service-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem;margin:2rem 0}.service-card{display:flex;flex-direction:column;gap:.25rem;padding:1.3rem;border-radius:var(--radius);background:#FFFFFF;box-shadow:var(--shadow);text-decoration:none;border-top:5px solid #50BFFF}.service-card strong{font-size:1.05rem}.service-card span{color:var(--muted)}.plain-service-list{columns:3;column-gap:2rem;padding-left:1.2rem}.split{display:grid;grid-template-columns:1.25fr .75fr;gap:3rem;align-items:start}.contact-card{padding:2rem;border-radius:var(--radius);background:#0C2E51;color:#FFFFFF;box-shadow:var(--shadow)}.contact-card h2{color:#FFFFFF}.review-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem}.review-grid blockquote{margin:0;padding:1.4rem;border-radius:var(--radius);background:#FFFFFF;border:1px solid rgb(12 46 81 / .13);box-shadow:0 10px 30px rgb(2 28 34 / .08)}.review-grid cite{font-weight:800;color:#0C2E51}.faq-list{display:grid;gap:.75rem}.faq-list details{padding:1rem 1.2rem;border-radius:12px;background:#FFFFFF;border:1px solid rgb(12 46 81 / .15)}.faq-list summary{font-weight:850;cursor:pointer;color:#0C2E51}.page-hero{padding:5rem 1.25rem;background:linear-gradient(115deg,#0C2E51,#021C22);color:#FFFFFF;border-bottom:7px solid #F7E841}.page-hero h1{color:#FFFFFF;margin:0}.source-content h2,.source-content h3{color:#0C2E51;margin-top:2rem}.source-content p{max-width:76ch}.inquiry-form{display:grid;grid-template-columns:1fr 1fr;gap:.5rem 1rem}.inquiry-form label{font-weight:800;margin-top:.5rem}.inquiry-form input,.inquiry-form select,.inquiry-form textarea{width:100%;min-height:48px;padding:.7rem;border:1px solid #71828a;border-radius:8px;background:#FFFFFF;font:inherit}.inquiry-form textarea,.inquiry-form button,.inquiry-form .form-status{grid-column:1/-1}.inquiry-form button{justify-self:start;min-height:48px;border-radius:999px;padding:.7rem 1.3rem;font:inherit;font-weight:900;cursor:pointer}.form-status{font-size:.9rem;color:#42545c}footer{padding:3.5rem 1.25rem;background:#021C22;color:#FFFFFF}footer a{color:#FFFFFF}footer h2{font-size:1.1rem;color:#F7E841}.footer-grid{max-width:1180px;margin:auto;display:grid;grid-template-columns:1.2fr 1fr 1fr;gap:2rem}.footer-grid img{background:#FFFFFF;border-radius:10px;padding:.4rem}.mobile-nav-toggle{display:none;min-width:44px;min-height:44px;align-items:center;justify-content:center;border:2px solid currentColor;border-radius:.5rem;background:transparent;color:inherit;cursor:pointer}.mobile-nav-toggle__icon,.mobile-nav-toggle__icon span{display:block}.mobile-nav-toggle__icon{width:1.5rem}.mobile-nav-toggle__icon span{height:2px;margin:.28rem 0;background:currentColor}@media(max-width:768px){.mobile-nav-enhanced .mobile-nav-toggle{display:inline-flex}.mobile-nav-enhanced .nav{position:absolute;inset-inline:0;top:100%;z-index:1000;display:none;flex-direction:column;align-items:stretch;padding:.75rem 1.25rem;background:#FFFFFF;border-top:1px solid rgb(12 46 81 / .2);box-shadow:0 .75rem 1.5rem rgb(0 0 0 / .18)}.mobile-nav-enhanced .nav[data-mobile-open="true"]{display:flex}.mobile-nav-enhanced .nav a{min-height:44px;display:flex;align-items:center}.mobile-nav-enhanced .header-cta{display:inline-flex}.header-inner{gap:.55rem;padding-inline:.75rem}.brand img{width:110px;height:auto}.header-cta{padding:.55rem .7rem;font-size:.83rem}.hero-media{object-position:68% center}.hero,.hero-overlay{min-height:600px}.hero-overlay{background:linear-gradient(90deg,rgb(2 28 34 / .94),rgb(12 46 81 / .68))}.hero-copy{margin:0;padding:4rem 1.25rem 7rem;width:100%}.hero h1{font-size:2.75rem}.service-grid,.review-grid,.split,.footer-grid{grid-template-columns:1fr}.plain-service-list{columns:1}.inquiry-form{grid-template-columns:1fr}.concept-banner{text-align:left;font-size:.82rem}.section,.form-section{padding:3.5rem 1rem}}@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.site-header{transition:none}}'''

JS = r'''document.querySelectorAll('.mobile-nav-toggle[aria-controls]').forEach((toggle)=>{const panel=document.getElementById(toggle.getAttribute('aria-controls'));if(!panel)return;const mobileQuery=window.matchMedia('(max-width: 768px)');const closeMenu=({restoreFocus=false}={})=>{toggle.setAttribute('aria-expanded','false');toggle.setAttribute('aria-label','Open navigation menu');panel.dataset.mobileOpen='false';if(restoreFocus)toggle.focus();};document.documentElement.classList.add('mobile-nav-enhanced');closeMenu();toggle.addEventListener('click',()=>{const opening=toggle.getAttribute('aria-expanded')!=='true';toggle.setAttribute('aria-expanded',String(opening));toggle.setAttribute('aria-label',opening?'Close navigation menu':'Open navigation menu');panel.dataset.mobileOpen=String(opening);});panel.addEventListener('click',(event)=>{if(event.target.closest('a')&&mobileQuery.matches)closeMenu();});document.addEventListener('keydown',(event)=>{if(event.key==='Escape'&&toggle.getAttribute('aria-expanded')==='true')closeMenu({restoreFocus:true});});document.addEventListener('click',(event)=>{if(mobileQuery.matches&&toggle.getAttribute('aria-expanded')==='true'&&!panel.contains(event.target)&&!toggle.contains(event.target))closeMenu();});mobileQuery.addEventListener?.('change',()=>closeMenu());});const header=document.querySelector('.site-header');if(header){const syncHeader=()=>header.classList.toggle('is-condensed',scrollY>24);syncHeader();addEventListener('scroll',syncHeader,{passive:true});}'''

if __name__ == "__main__":
    build()
