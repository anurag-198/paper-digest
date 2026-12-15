"""Package the app as one portable HTML file, including past editions."""
import json
import os
import re

from digest import PROFILE, ROOT, history


def build():
    target = ROOT / "dist"
    target.mkdir(exist_ok=True)
    editions = history()
    if not editions:
        raise ValueError("At least one complete edition is required")
    repo = os.getenv("GITHUB_REPOSITORY", "anurag-198/paper-digest")
    data = dict(profile=PROFILE, editions=editions, repository="https://github.com/" + repo)
    html = (ROOT / "index.html").read_text()
    styles = (ROOT / "style.css").read_text()
    html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>{styles}</style>")
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    (target / "digest.json").write_text(payload)
    scripts = ["window.digest = " + payload.replace("<", r"\u003c") + ";"]
    for script in ["orbit.js", "app.js"]:
        scripts.append((ROOT / script).read_text())
    html = re.sub(r'<script src="[^"]+" defer></script>\n', '', html)
    html = html.replace("</body>", "<script>\n" + "\n".join(scripts) + "</script>\n</body>")
    (target / "index.html").write_text(html)
    print(f"Built {len(editions)} editions through {editions[0]['date']}")


if __name__ == "__main__":
    build()
