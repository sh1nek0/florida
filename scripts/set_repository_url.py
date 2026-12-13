"""Attach the actual CI repository URL; never ship a guessed GitHub link."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

path = Path('web/public/data/manifest.json')
url = os.environ['REPOSITORY_URL']
parsed = urlsplit(url)
if parsed.scheme != 'https' or parsed.hostname != 'github.com' or len(parsed.path.strip('/').split('/')) != 2:
    raise ValueError('Expected an actual GitHub repository URL')
data = json.loads(path.read_text(encoding='utf-8'))
data['repository_url'] = url
path.write_text(json.dumps(data, ensure_ascii=False), encoding='utf-8')
