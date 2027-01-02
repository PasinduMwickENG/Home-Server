"""Create the Vercel copy in remote/ from templates/index.html. Rerun after UI changes."""
import re
import shutil
from pathlib import Path

root = Path(__file__).parent
html = (root / "templates/index.html").read_text(encoding="utf-8")
html, n = re.subn(r"\{\{\s*states\|tojson\s*\}\}", "{}", html)
assert n == 1, "states placeholder not found"

v = "https://www.gstatic.com/firebasejs/10.12.2/firebase-"
scripts = "".join(f'<script src="{v}{m}-compat.js"></script>\n' for m in ("app", "auth", "database"))
scripts += '<script src="/config.js"></script>\n<script src="/remote.js"></script>\n'
assert "<script>" in html
html = html.replace("<script>", scripts + "<script>", 1)

(root / "remote/index.html").write_text(html, encoding="utf-8")
shutil.copy(root / "static/house.jpg", root / "remote/house.jpg")
print("Built remote/")
