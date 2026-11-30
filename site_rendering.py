from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

import nh3
from bs4 import BeautifulSoup, Tag
from markupsafe import Markup

from authors import primary_author_profile
from config import Config

if TYPE_CHECKING:
    from artifacts import ReleaseArtifact


_SENTENCE_RE = re.compile(r"(?<=[.!?])\s+")
_ARTICLE_HTML_CLEANER = nh3.Cleaner(
    tags={
        "a", "b", "blockquote", "br", "cite", "code", "dd", "div", "dl", "dt", "em",
        "figcaption", "figure", "h2", "h3", "h4", "h5", "h6", "hr", "i", "li", "ol",
        "p", "pre", "q", "section", "small", "span", "strong", "sub", "sup", "table",
        "tbody", "td", "th", "thead", "time", "tr", "u", "ul",
    },
    clean_content_tags={
        "embed", "form", "iframe", "math", "noscript", "object", "script", "style", "svg",
        "template",
    },
    attributes={
        "a": {"href", "title", "target"},
        "div": {"class", "data-key-takeaways"},
        "section": {"class", "id", "data-key-takeaways"},
        "span": {"class"},
        "h2": {"id"},
        "h3": {"id"},
        "h4": {"id"},
        "h5": {"id"},
        "h6": {"id"},
        "time": {"datetime"},
        "ul": {"data-key-takeaways"},
    },
    url_schemes={"http", "https", "mailto"},
    link_rel="noopener noreferrer",
)


@dataclass(frozen=True, slots=True)
class PublisherProfile:
    name: str
    description: str
    site_url: str
    logo_path: str
    linkedin_url: str
    x_url: str

def publisher_profile(config: Config) -> PublisherProfile:
    return PublisherProfile(
        name="Folloze",
        description=(
            "Folloze is an AI orchestration platform for B2B go-to-market teams, "
            "built to help marketers scale campaigns, activate buyer signals, and "
            "connect engagement to pipeline."
        ),
        site_url="https://www.folloze.com",
        logo_path="/folloze-logo.png",
        linkedin_url="https://www.linkedin.com/company/folloze/",
        x_url="https://twitter.com/folloze",
    )


def author_profile(config: Config) -> dict[str, Any]:
    author = primary_author_profile()
    author_url = absolute_url(config.site.origin, f"/authors/{author.slug}")
    image_url = absolute_url(config.site.origin, author.image_path)
    return {
        "author_id": author.author_id,
        "name": author.name,
        "slug": author.slug,
        "role_slug": author.role_slug,
        "role": author.role,
        "team": author.team,
        "short_bio": author.short_bio,
        "long_bio": author.long_bio,
        "linkedin_url": author.linkedin_url,
        "x_url": author.x_url,
        "image_path": author.image_path,
        "image_url": image_url,
        "url": author_url,
        "same_as": [author.linkedin_url, author.x_url],
    }


def publisher_profile_dict(config: Config) -> dict[str, Any]:
    publisher = publisher_profile(config)
    return {
        "name": publisher.name,
        "description": publisher.description,
        "site_url": publisher.site_url,
        "logo_path": publisher.logo_path,
        "logo_url": absolute_url(config.site.origin, publisher.logo_path),
        "linkedin_url": publisher.linkedin_url,
        "x_url": publisher.x_url,
        "same_as": [publisher.site_url, publisher.linkedin_url, publisher.x_url],
    }


def absolute_url(origin: str, route: str) -> str:
    base = origin.rstrip("/")
    path = route if route.startswith("/") else f"/{route}"
    return f"{base}{path}"


def canonical_url_for_route(config: Config, route: str) -> str:
    return absolute_url(config.site.origin, route)


def retarget_release_artifact(artifact: "ReleaseArtifact", config: Config) -> "ReleaseArtifact":
    canonical_url = canonical_url_for_route(config, artifact.route)
    json_ld = artifact.json_ld
    if artifact.canonical_url and artifact.canonical_url != canonical_url:
        json_ld = json_ld.replace(artifact.canonical_url, canonical_url)
    return replace(artifact, canonical_url=canonical_url, json_ld=json_ld)


def normalize_article_body(body_html: str) -> str:
    soup = BeautifulSoup(body_html, "html.parser")
    for heading in soup.find_all("h1"):
        heading.name = "h2"
    for table in soup.find_all("table"):
        _normalize_table(table, soup)
    return _ARTICLE_HTML_CLEANER.clean(str(soup))


def html_safe_json_ld(value: str) -> Markup:
    """Keep JSON-LD valid while preventing a script element from closing early."""
    return Markup(value.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"))


def extract_takeaways(body_html: str, limit: int = 4) -> list[str]:
    soup = BeautifulSoup(body_html, "html.parser")
    takeaways = _takeaways_from_table(soup, limit)
    if len(takeaways) >= limit:
        return takeaways[:limit]

    for paragraph in soup.find_all("p"):
        text = _clean_text(paragraph.get_text(" ", strip=True))
        if len(text) < 60:
            continue
        sentence = _SENTENCE_RE.split(text)[0].strip()
        if not sentence:
            continue
        if len(sentence) > 220:
            sentence = sentence[:217].rstrip() + "..."
        sentence = sentence.rstrip(".") + "."
        if sentence not in takeaways:
            takeaways.append(sentence)
        if len(takeaways) == limit:
            break
    return takeaways[:limit]


def build_article_json_ld(artifact: "ReleaseArtifact", config: Config) -> str:
    author = author_profile(config)
    publisher = publisher_profile_dict(config)
    graph = _load_json_ld_nodes(artifact.json_ld)
    normalized_graph: list[dict[str, Any]] = []
    found_primary = False

    for node in graph:
        if not isinstance(node, dict):
            continue
        current = copy.deepcopy(node)
        node_type = current.get("@type")
        node_types = node_type if isinstance(node_type, list) else [node_type]
        node_types = [value for value in node_types if isinstance(value, str)]
        if any(value in {"Article", "BlogPosting", "TechArticle", "HowTo"} for value in node_types):
            found_primary = True
            current["headline"] = artifact.title
            current["name"] = current.get("name") or artifact.title
            current["description"] = artifact.meta_description
            current["author"] = _person_ref(author)
            current["publisher"] = _organization_ref(publisher)
            current["mainEntityOfPage"] = {"@type": "WebPage", "@id": artifact.canonical_url}
            current["url"] = artifact.canonical_url
            current["datePublished"] = artifact.published_date
            current["dateModified"] = artifact.published_date
        if any(value == "FAQPage" for value in node_types):
            current["mainEntityOfPage"] = {"@type": "WebPage", "@id": artifact.canonical_url}
        normalized_graph.append(current)

    if not found_primary:
        normalized_graph.insert(
            0,
            {
                "@type": "Article",
                "headline": artifact.title,
                "description": artifact.meta_description,
                "author": _person_ref(author),
                "publisher": _organization_ref(publisher),
                "mainEntityOfPage": {"@type": "WebPage", "@id": artifact.canonical_url},
                "url": artifact.canonical_url,
                "datePublished": artifact.published_date,
                "dateModified": artifact.published_date,
                "keywords": ", ".join(artifact.target_keywords),
            },
        )

    normalized_graph.extend(
        [
            _organization_node(publisher),
            _person_node(author),
            _web_page_node(
                name=artifact.title,
                description=artifact.meta_description,
                url=artifact.canonical_url,
            ),
            _breadcrumb_node(
                [
                    ("Home", "/"),
                    ("Blog", "/blog"),
                    (artifact.title, artifact.route),
                ],
                config,
            ),
        ]
    )
    return json.dumps({"@context": "https://schema.org", "@graph": normalized_graph}, indent=2)


def build_generic_page_json_ld(
    *,
    config: Config,
    page_type: str,
    name: str,
    description: str,
    route: str,
    breadcrumb_pairs: list[tuple[str, str]],
) -> str:
    publisher = publisher_profile_dict(config)
    page_url = absolute_url(config.site.origin, route)
    graph: list[dict[str, Any]] = [
        _organization_node(publisher),
        {
            "@type": page_type,
            "name": name,
            "headline": name,
            "description": description,
            "url": page_url,
            "mainEntityOfPage": page_url,
            "publisher": _organization_ref(publisher),
        },
        _web_page_node(name=name, description=description, url=page_url),
        _breadcrumb_node(breadcrumb_pairs, config),
    ]
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, indent=2)


def build_author_page_json_ld(config: Config, posts: list[dict[str, Any]]) -> str:
    author = author_profile(config)
    publisher = publisher_profile_dict(config)
    page_url = author["url"]
    author_route = f"/authors/{author['slug']}"
    graph: list[dict[str, Any]] = [
        _organization_node(publisher),
        _person_node(author),
        {
            "@type": "ProfilePage",
            "name": author["name"],
            "headline": author["name"],
            "description": author["short_bio"],
            "url": page_url,
            "mainEntity": _person_ref(author),
            "publisher": _organization_ref(publisher),
            "hasPart": [
                {
                    "@type": "Article",
                    "headline": post["title"],
                    "url": post["canonical_url"],
                }
                for post in posts
            ],
        },
        _breadcrumb_node(
            [
                ("Home", "/"),
                ("Author", author_route),
                (author["name"], author_route),
            ],
            config,
        ),
    ]
    return json.dumps({"@context": "https://schema.org", "@graph": graph}, indent=2)


def _load_json_ld_nodes(raw_json_ld: str) -> list[Any]:
    try:
        payload = json.loads(raw_json_ld)
    except json.JSONDecodeError:
        return []
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("@graph"), list):
        return payload["@graph"]
    if isinstance(payload, dict):
        return [payload]
    return []


def _person_ref(author: dict[str, Any]) -> dict[str, str]:
    return {"@type": "Person", "@id": author["url"], "name": author["name"]}


def _organization_ref(publisher: dict[str, Any]) -> dict[str, str]:
    return {"@type": "Organization", "@id": publisher["site_url"], "name": publisher["name"]}


def _organization_node(publisher: dict[str, Any]) -> dict[str, Any]:
    return {
        "@type": "Organization",
        "@id": publisher["site_url"],
        "name": publisher["name"],
        "url": publisher["site_url"],
        "description": publisher["description"],
        "logo": {
            "@type": "ImageObject",
            "url": publisher["logo_url"],
        },
        "sameAs": publisher["same_as"],
    }


def _person_node(author: dict[str, Any]) -> dict[str, Any]:
    return {
        "@type": "Person",
        "@id": author["url"],
        "name": author["name"],
        "description": author["long_bio"],
        "jobTitle": author["role"],
        "url": author["url"],
        "worksFor": {"@type": "Organization", "@id": "https://www.folloze.com"},
        "image": {
            "@type": "ImageObject",
            "url": author["image_url"],
        },
        "sameAs": author["same_as"],
    }


def _web_page_node(*, name: str, description: str, url: str) -> dict[str, Any]:
    return {
        "@type": "WebPage",
        "@id": url,
        "name": name,
        "description": description,
        "url": url,
    }


def _breadcrumb_node(
    breadcrumb_pairs: list[tuple[str, str]],
    config: Config,
) -> dict[str, Any]:
    return {
        "@type": "BreadcrumbList",
        "itemListElement": [
            {
                "@type": "ListItem",
                "position": index,
                "name": label,
                "item": absolute_url(config.site.origin, route),
            }
            for index, (label, route) in enumerate(breadcrumb_pairs, start=1)
        ],
    }


def _normalize_table(table: Tag, soup: BeautifulSoup) -> None:
    direct_rows = [child for child in table.children if isinstance(child, Tag) and child.name == "tr"]
    if direct_rows:
        header_row = direct_rows[0] if direct_rows[0].find("th") else None
        if header_row and table.find("thead") is None:
            thead = soup.new_tag("thead")
            thead.append(header_row.extract())
            table.insert(0, thead)
        body_rows = [row for row in direct_rows if row.parent == table]
        if body_rows:
            tbody = table.find("tbody")
            if tbody is None:
                tbody = soup.new_tag("tbody")
                table.append(tbody)
            for row in body_rows:
                tbody.append(row.extract())
    elif table.find("tbody") is None and table.find("thead") is not None:
        tbody = soup.new_tag("tbody")
        for sibling in list(table.children):
            if isinstance(sibling, Tag) and sibling.name == "tr":
                tbody.append(sibling.extract())
        if tbody.contents:
            table.append(tbody)


def _takeaways_from_table(soup: BeautifulSoup, limit: int) -> list[str]:
    table = soup.find("table")
    if not table:
        return []
    rows = table.find_all("tr")
    if not rows:
        return []
    takeaways: list[str] = []
    headers = [_clean_text(cell.get_text(" ", strip=True)) for cell in rows[0].find_all(["th", "td"])]
    for row in rows[1:]:
        cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in row.find_all(["th", "td"])]
        if len(cells) < 3:
            continue
        left_label = headers[1] if len(headers) > 1 else "Option 1"
        right_label = headers[2] if len(headers) > 2 else "Option 2"
        takeaways.append(
            f"{cells[0]}: {left_label} {cells[1]}, while {right_label} {cells[2]}."
        )
        if len(takeaways) == limit:
            break
    return takeaways


def _clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()
