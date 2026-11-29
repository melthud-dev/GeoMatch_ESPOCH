#!/usr/bin/env python3
"""Validación local sin dependencias externas para catálogos del kit."""
from pathlib import Path
import csv, json, sys
ROOT=Path(__file__).resolve().parents[1]
errors=[]

def load(rel):
    try:
        return json.loads((ROOT/rel).read_text(encoding='utf-8'))
    except Exception as e:
        errors.append(f'{rel}: {e}')
        return {}

src=load('catalog/sources.json').get('sources',[])
var=load('catalog/variables.json').get('variables',[])
load('catalog/country_profiles.json')
for rel in ['schemas/dataset_metadata.schema.json','schemas/source_record.schema.json','schemas/model_output.schema.json','templates/dataset_metadata.example.json','templates/model_output.example.json']:
    load(rel)
ids=[s.get('source_id') for s in src]
if len(ids)!=len(set(ids)): errors.append('source_id duplicado')
known=set(ids)
for s in src:
    for k in ['source_id','name','organization','access_url','documentation_url','verified_on']:
        if not s.get(k): errors.append(f"fuente {s.get('source_id')}: falta {k}")
for v in var:
    for sid in v.get('primary_source_ids',[]):
        if sid not in known: errors.append(f"variable {v.get('variable_id')}: fuente desconocida {sid}")
for rel in ['catalog/sources.csv','catalog/variables.csv']:
    try:
        with (ROOT/rel).open(encoding='utf-8',newline='') as f: list(csv.DictReader(f))
    except Exception as e: errors.append(f'{rel}: {e}')
if errors:
    print('\n'.join('ERROR: '+x for x in errors)); sys.exit(1)
print(f'OK: {len(src)} fuentes, {len(var)} variables, JSON/CSV legibles y referencias consistentes.')
