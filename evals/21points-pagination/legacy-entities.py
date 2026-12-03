"""Remove relationshipWithBuiltInEntity from .jhipster/*.json, like entities generated before JHipster 8."""
import json
from pathlib import Path

for path in Path('.jhipster').glob('*.json'):
    entity = json.loads(path.read_text())
    for relationship in entity.get('relationships', []):
        relationship.pop('relationshipWithBuiltInEntity', None)
    path.write_text(json.dumps(entity, indent=2) + '\n')
