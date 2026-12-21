"""Exercise range boundaries against the actual Home and deferred Reader DOMs."""
from hashlib import sha256
from urllib.parse import urlsplit

from tools import pages, strict_json


def inputs(root, paths):
    home = pages.load_page(root / "index.html")

    def resource(key):
        url, = set(home.xpath('//meta[@name=$key]/@content', key=key))
        return pages.local_json(root, url)

    guide = resource("guide-reader-resource")
    search = resource("guide-search-resource")
    if search["schemaVersion"] == 2:
        search = pages.decode_search(search)
    scopes, articles = {}, {}
    for path in paths:
        doc = pages.load_page(root / (path.lstrip("/") + ".html"))
        script, = doc.xpath('//*[@id="guide-reader-scope"]')
        scopes[path] = strict_json.loads(script.text)
        article, = doc.xpath('//article[contains(concat(" ", normalize-space(@class), " "), " medical-guide ")]')
        articles[path] = article.xpath(".//*[@id]/@id")
    expected = {key: urlsplit(target).path for key, target in search["anchors"].items()
                if urlsplit(target).path != "/"}
    return dict(home=(root / "index.html").read_text(), guide=guide["html"],
                signature=guide["sourceSignature"], scopes=scopes, articles=articles, expected=expected)


# The signature format is the canonical DOM serialization documented in
# tools/rebase_reader_scopes.py. Check the current bytes independently of that migration.
INSPECT = """({home, guide, signature, scopes, articles, expected}) => {
    const article = source => {
        const doc = new DOMParser().parseFromString(source, 'text/html');
        // The deferred article is a direct child of body. The page wraps it in main.
        const nodes = doc.querySelectorAll('article.medical-guide');
        if (nodes.length !== 1) throw Error('Expected one complete guide');
        nodes[0].querySelectorAll(':scope > script[type="application/ld+json"],' +
            'script[type="application/ld+json"][data-page-answers]').forEach(el => el.remove());
        return nodes[0];
    };
    const tree = node => {
        const children = Array.from(node.childNodes, tree);
        if (node.nodeType !== 1) return [node.nodeType, node.nodeValue, children];
        const attrs = Array.from(node.attributes, a => [a.namespaceURI, a.name, a.value]);
        attrs.sort((a,b) => JSON.stringify(a) < JSON.stringify(b) ? -1 :
                            JSON.stringify(a) > JSON.stringify(b) ? 1 : 0);
        return [1, node.namespaceURI, node.localName, attrs, children];
    };
    const root = article(guide);
    const canonical = JSON.stringify(tree(root));
    if (canonical !== JSON.stringify(tree(article(home)))) throw Error('Reader DOM differs from home');
    const point = ({path, offset}) => {
        let node = root;
        for (const i of path) {
            if (!Number.isInteger(i) || i < 0 || !node.childNodes[i]) throw Error('Invalid Reader path');
            node = node.childNodes[i];
        }
        if (!Number.isInteger(offset) || offset < 0) throw Error('Invalid Reader offset');
        return [node, offset];
    };
    const selected = new Map();
    const guideIds = Array.from(root.querySelectorAll('[id]'), el => el.id);
    let ranges = 0, destinations = 0;
    for (const [page, scope] of Object.entries(scopes)) {
        if (scope.sourceSignature !== signature || !scope.ranges.length) throw Error('Stale scope ' + page);
        const ids = new Set();
        const cursor = root.ownerDocument.createRange();
        let previous;
        cursor.setStart(...point(scope.insertion));
        for (const {start, end} of scope.ranges) {
            const range = root.ownerDocument.createRange();
            range.setStart(...point(start));
            range.setEnd(...point(end));
            if (range.collapsed || (!previous && cursor.compareBoundaryPoints(Range.START_TO_START, range)) ||
                (previous && previous.compareBoundaryPoints(Range.START_TO_END, range) > 0))
                throw Error('Empty, misplaced or overlapping selection ' + page);
            for (const el of range.cloneContents().querySelectorAll('[id]')) ids.add(el.id);
            ranges++;
            previous = range;
        }
        // Partial ancestors may be cloned into more than one range. Compare
        // distinct IDs in guide order. Standalone video pages move the caption.
        const article = new Set(articles[page]);
        const shared = guideIds.filter(id => article.has(id));
        if (!shared.length || JSON.stringify([...ids]) !== JSON.stringify(shared)) {
            const extra = [...ids].filter(id => !article.has(id));
            const missing = shared.filter(id => !ids.has(id));
            throw Error('Reader selection differs from ' + page +
                ' extra=' + extra + ' missing=' + missing);
        }
        destinations += ids.size;
        selected.set(page, ids);
    }
    for (const [key, path] of Object.entries(expected)) {
        if (!selected.get(path)?.has(key)) throw Error('Missing Reader destination ' + path + '#' + key);
    }
    return {canonical, pages: selected.size, ranges, destinations, anchors: Object.keys(expected).length};
}"""


def inspect(page, data):
    result = page.evaluate(INSPECT, data)
    if sha256(result.pop("canonical").encode()).hexdigest() != data["signature"]:
        raise ValueError("Reader signature does not match the article DOM")
    return result


def check_reader_ranges(browser, root, paths):
    page = browser.new_page(service_workers="block")
    try:
        page.route("**/*", lambda route: route.abort())
        return inspect(page, inputs(root, paths))
    finally:
        page.close()
