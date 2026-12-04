"""Package-name helpers shared by analyzers and the graph builder."""

from __future__ import annotations

import re

_SEPARATORS = re.compile(r"[-_.]+")


def normalize_python_name(name: str) -> str:
    """Normalize a Python distribution name following PEP 503."""
    return _SEPARATORS.sub("-", name).lower()


# Import names whose distribution name differs from the import name.
# This is a small, hand-written table of very common cases. Matches made through
# it are reported with MEDIUM confidence, never HIGH.
KNOWN_IMPORT_TO_DISTRIBUTION: dict[str, str] = {
    "yaml": "pyyaml",
    "PIL": "pillow",
    "cv2": "opencv-python",
    "sklearn": "scikit-learn",
    "bs4": "beautifulsoup4",
    "dateutil": "python-dateutil",
    "dotenv": "python-dotenv",
    "jwt": "pyjwt",
    "attr": "attrs",
    "git": "gitpython",
    "serial": "pyserial",
    "OpenSSL": "pyopenssl",
    "docx": "python-docx",
    "pptx": "python-pptx",
    "magic": "python-magic",
    "MySQLdb": "mysqlclient",
    "psycopg2": "psycopg2-binary",
    "jose": "python-jose",
    "flask_cors": "flask-cors",
    "flask_sqlalchemy": "flask-sqlalchemy",
    "flask_migrate": "flask-migrate",
    "google": "protobuf",
}
