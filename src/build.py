"""Put build/data.json into the page template and write build/index.html."""
import json
from pathlib import Path

data = json.loads(Path("build/data.json").read_text())
page = Path("src/template.html").read_text()
# Escape "<" so the JSON can never close the <script> tag.
page = page.replace("/*DATA*/null", json.dumps(data).replace("<", "\\u003c"))
Path("build/index.html").write_text(page)
print("Wrote build/index.html")
