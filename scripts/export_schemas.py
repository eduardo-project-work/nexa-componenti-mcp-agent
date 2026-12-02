"""Esporta il catalogo dei tool pubblicato da tools/list in docs/tool_schemas.json."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from contracts import MODEL_WRITE, TOOLS  # noqa: E402

target = Path(__file__).resolve().parent.parent / 'docs' / 'tool_schemas.json'
target.write_text(json.dumps({'tools': TOOLS, 'model_write_schema': MODEL_WRITE}, indent=2, ensure_ascii=False) + '\n',
                  encoding='utf-8')
print(target.name, len(TOOLS), 'tool')
