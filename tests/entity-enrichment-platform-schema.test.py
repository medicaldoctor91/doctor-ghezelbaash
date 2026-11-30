"""Lossless schema evolution for the new retrieval tables, no network."""
import sys,json,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'.github/scripts'))
import pyarrow as pa
import platform_bundle as b
class TestSchema(unittest.TestCase):
    def test_all_three_tables_preserve_nested_values_and_omission(self):
        for name,fields in b.ENTITY_ENRICHMENT_FIELDS.items():
            values=[{'existing':'x',**{k:{'nested':[1,None,'فارسی']} for k in fields}},{'existing':'y',fields[0]:None},{'existing':'z'}]
            spec={'sourceFields':['existing'],'jsonEncodedFields':[],'fields':['existing','_source_omitted_fields']}
            schema=pa.schema([('existing',pa.string()),('_source_omitted_fields',pa.string())])
            schema,encoded=b.extend_entity_schema(name,values,spec,schema)
            projected=[]
            for r in values:
                row={k:json.dumps(r[k],ensure_ascii=False) if k in encoded and r.get(k) is not None else r.get(k) for k in spec['sourceFields']}
                row['_source_omitted_fields']=json.dumps([k for k in spec['sourceFields'] if k not in r])
                projected.append(row)
            self.assertEqual([b.reconstruct(r,encoded) for r in pa.Table.from_pylist(projected,schema=schema).to_pylist()],values)
            self.assertEqual(set(fields),encoded)
    def test_unknown_fields_fail(self):
        with self.assertRaises(AssertionError):
            b.extend_entity_schema('clinical_answers',[{'unexpected':1}],{'sourceFields':[],'jsonEncodedFields':[]},pa.schema([]))
if __name__=='__main__':unittest.main()
