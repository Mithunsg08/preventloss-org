"""Gives the hand-made articles the new site shell (header, footer, fonts, colour variables) without touching their content.
Idempotent: the header and footer sit between markers and are replaced on every run."""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sitegen as sg  # noqa: E402

NAV = re.compile(r"<!--pl:nav-->.*?<!--/pl:nav-->|<nav class=\"site-nav\".*?</nav>", re.S)
FOOT = re.compile(r"<!--pl:footer-->.*?<!--/pl:footer-->|<footer class=\"site-footer\".*?</footer>", re.S)
NOTE = ('<aside class="about-note"><strong>About this article.</strong> Mithun GS, who works in loss prevention, chose the topic. It was drafted with AI and '
        'checked against named sources. General information, not legal or financial advice. <a href="/about.html">How we make these</a>.</aside>')


def reskin(page):
    out = page
    if "/assets/css/legacy.css" not in out:
        v = sg.asset_version()
        links = (f'<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
                 f'<link rel="stylesheet" href="{sg.FONTS}"><link rel="stylesheet" href="/assets/css/legacy.css?v={v}">')
        out = out.replace("</head>", links + "\n</head>", 1)
    out = re.sub(r"(/assets/css/legacy\.css\?v=)[0-9a-f]+", lambda m: m.group(1) + sg.asset_version(), out)
    out = NAV.sub(lambda m: "<!--pl:nav-->" + sg.nav("articles", "#main-content") + "<!--/pl:nav-->", out, count=1)
    out = FOOT.sub(lambda m: "<!--pl:footer-->" + sg.footer() + "<!--/pl:footer-->", out, count=1)
    if "about-note" not in out:
        out = out.replace("</main>", NOTE + "\n</main>", 1)
    if "/assets/js/site.js" not in out:
        out = out.replace("</body>", '<script src="/assets/js/site.js" defer></script>\n</body>', 1)
    if 'class="no-fonts"' not in out and "classList.add('js')" not in out:
        out = out.replace("</head>", "<script>document.documentElement.classList.add('js')</script>\n</head>", 1)
    return out
