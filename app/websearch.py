"""Поиск по публичным страницам правовых порталов. Без загрузки самих документов."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPException
from urllib.parse import urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from bs4 import BeautifulSoup

from search import terms


@dataclass(frozen=True)
class Portal:
    host: str
    param: str
    path: str
    container: str
    link: str
    snippet: str
    marker: str

    def url(self, query):
        return f"https://{self.host}{self.path}?" + urlencode({self.param: query})


PORTALS = (
    Portal("legalacts.ru", "term", "/search/", ".search_result", "h3 a[href]", "p", 'form[action="/search/"]'),
    Portal("mintrans.gov.ru", "value", "/search", ".document-list-item, .news-list-item",
           'a[href^="/documents/"], a.news-text[href]', ".date-span", "#total-search"),
)
MAX_QUERY = 180
MAX_BYTES = 1_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def fetch(url):
    request = Request(url, headers={"User-Agent": "VegaReference/1.0", "Accept": "text/html"})
    with build_opener(NoRedirect()).open(request, timeout=5) as response:
        if response.headers.get_content_type() != "text/html":
            raise ValueError("Ожидался HTML")
        page = response.read(MAX_BYTES + 1)
        if len(page) > MAX_BYTES:
            raise ValueError("Слишком большая страница")
        return page


def safe_url(host, href):
    # В выдаче бывают относительные и старые HTTP-ссылки.
    if not href or href.startswith("#") or "\\" in href or any(c.isspace() for c in href):
        return None
    try:
        parts = urlsplit(urljoin(f"https://{host}/", href))
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or parts.netloc.lower() != host or parts.path == "/":
        return None
    return parts._replace(scheme="https", fragment="").geturl()


def excerpt(node, limit):
    if node is None:
        return ""
    text = " ".join(node.get_text().split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def parse(portal, page, query=""):
    soup = BeautifulSoup(page.decode("utf-8", errors="replace"), "html.parser")
    found = {}
    items = soup.select(portal.container)
    # Документы министерства показываем перед новостями.
    items.sort(key=lambda item: "news-list-item" in item.get("class", []))
    for item in items:
        link = item.select_one(portal.link)
        if not link:
            continue
        url = safe_url(portal.host, link["href"])
        title = excerpt(link, 190)
        snippet = excerpt(item.select_one(portal.snippet), 260)
        download = item.select_one(".download-item-text")
        if download:
            snippet = " · ".join(filter(None, (snippet, title)))
            title = excerpt(download, 190)
        if url and title and url not in found:
            found[url] = {"url": url, "title": title, "snippet": snippet}
        if len(found) >= 30:
            break
    if not found and not soup.select_one(portal.marker):
        raise ValueError("Не удалось распознать выдачу")
    wanted = terms(query)

    def relevance(result):
        headline = terms(result["title"])
        matches = wanted & (headline | terms(result["snippet"]))
        return len(matches), len(wanted & headline)

    ranked = sorted(found.values(), key=relevance, reverse=True)[:5]
    for result in ranked:
        result["partial"] = relevance(result)[0] < len(wanted)
    return ranked


def lookup(portal, query):
    url = portal.url(query)
    try:
        items = parse(portal, fetch(url), query)
    except (OSError, HTTPException, ValueError):
        items = None
    return {"host": portal.host, "url": url, "results": items}


def search(query):
    with ThreadPoolExecutor(max_workers=len(PORTALS)) as pool:
        return list(pool.map(lambda portal: lookup(portal, query), PORTALS))
