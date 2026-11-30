"""Same-record metadata alignment for the verified 1.3.6 cohort; no file/version/PID mutation."""
import copy, hashlib, io, json, sys
from pathlib import Path
from urllib.parse import urlencode
import requests
import pyarrow as pa
import pyarrow.parquet as pq
import mutable_platform_release as release
import zenodo_reviewed_metadata as metadata

SOURCE='b69cbed72c522f0951c1473fe24b71d7e9e548d5'
HF_REV='76e43f825eb5aefde604ef01c0996e0562f4420a'
FREEZE='4a26e8cb263c1a6b78b707e73944ae57dae25e286d9bc6c00732d18dcddf4650'
metadata.RECORD=24354791
metadata.DOI='10.5281/zenodo.24354791'
metadata.VERSION='1.3.6+zenodo.1'
metadata.ARCHIVE_SOURCE='eafb138d596a91504ed0af66e2557f52848e36b6'
metadata.PUBLIC=metadata.API+'records/'+str(metadata.RECORD)
metadata.DEPOSIT=metadata.API+'deposit/depositions/'+str(metadata.RECORD)
WORK=Path('/tmp/zenodo-136-verification')
ROOT=Path('/tmp/mutable-release')
verified=None

def verify_viewer(w):
    g=release.gates
    packing=release.load(w/'hf-stage/viewer/packaging.json')
    assert packing['sourceCommit']==SOURCE
    base='https://datasets-server.huggingface.co/'
    def endpoint(name, params):
        r=release.read(base+name+'?'+urlencode(params))
        return g.checked_viewer_json(r,HF_REV,name)
    expected=release.inventory(w/'hf-stage')
    for name,digest in expected.items():
        body=release.read(metadata.HUB+'/resolve/'+HF_REV+'/'+requests.utils.quote(name,safe='/')).content
        assert hashlib.sha256(body).hexdigest()==digest,('HF file',name)
    counts={c['config']:c['num_rows'] for c in endpoint('size',{'dataset':metadata.HF})['size']['configs']}
    exports=endpoint('parquet',{'dataset':metadata.HF})
    assert not exports['failed'] and not exports['pending'] and exports['partial'] is False
    result={}
    for config,spec in packing['tables'].items():
        assert counts[config]==spec['rows']
        shards=[x for x in exports['parquet_files'] if x['config']==config and x['split']=='train']
        assert shards
        expected_table=pq.read_table(w/'hf-stage'/spec['file'])
        actual=pa.concat_tables([pq.read_table(io.BytesIO(release.read(x['url']).content)) for x in shards])
        count=g.assert_viewer_export_rows(actual,expected_table,config)
        params={'dataset':metadata.HF,'config':config,'split':'train'}
        g.assert_viewer_preview_rows(endpoint('first-rows',params),expected_table.to_pylist(),config)
        g.assert_viewer_result_rows(endpoint('rows',{**params,'offset':0,'length':2}),expected_table.to_pylist(),config,'rows')
        stats={'status':'not-verified'}
        try:
            value=endpoint('statistics',params)
            assert 'statistics' in value
            stats={'status':'PASS'}
        except (requests.RequestException,AssertionError) as e:
            stats={'status':'unavailable','error':str(e)[:240]}
        result[config]={'rows':count,'convertedRowsExact':True,'preview':True,'rowsEndpoint':True,'statistics':stats}
    out={'revision':HF_REV,'filesSha256Matched':len(expected),'tables':result,'searchFilter':'not tested'}
    release.dump(WORK/'viewer-verification.json',out)
    return out

def verify_cohort(w):
    global verified
    assert release.sha(w/'frozen-sha256.json')==FREEZE
    plan=release.load(w/'release-plan.json')
    frozen=release.load(w/'frozen-sha256.json')
    metadata.guard_reviewed_plan(w,plan,frozen)
    assert (plan['sourceCommit'],plan['hfRevision'],plan['kaggleVersion'],plan['notebookVersion'],plan['notebookPreviousVersion'])==(SOURCE,HF_REV,44,24,23)
    release.guard_frozen(w)
    archive=release.load(w/'archive-baseline.json')
    release.verify_published_archive(WORK/'archive-before',release.DOI_POLICY,archive['sourceCommit'],release.read,expected=archive,verify_bytes=False)
    assert release.read(metadata.SITE+'release-provenance.json').content==(w/'website/release-provenance.json').read_bytes()
    assert release.read('https://huggingface.co/api/datasets/'+metadata.HF).json()['sha']==HF_REV
    assert release.read(metadata.HUB+'/resolve/'+HF_REV+'/release-provenance.json').content==(w/'hf-stage/release-provenance.json').read_bytes()
    info=release.read('https://api.kaggle.com/v1/datasets/view/'+metadata.KG).json()
    assert info['currentVersionNumber'] in {43,44}
    assert any(v['versionNumber']==44 and v['status'].lower()=='ready' for v in info['versions'])
    assert not any(v['versionNumber']>44 for v in info['versions'])
    client=release.kaggle_client()
    release.gates.guard_owner(client,44)
    if verified is None:
        exact=release.verify_exact_public_files(WORK/'kaggle44',metadata.KG,44,w/'kaggle',release.read)
        assert exact['filesSha256Matched']==48 and exact['packageChecksumsVerified']==47
        assert exact['sourceCommit']==SOURCE and exact['hfRevision']==HF_REV
        notebook=release.gates.verify_notebook(w,client)
        assert notebook['version']==24 and notebook['executionEvidence']['status']=='PASS'
        viewer=verify_viewer(w)
        verified={'exactKaggle':exact,'notebook':notebook,'viewer':viewer}
    nb=release.read('https://www.kaggle.com/api/v1/kernels/pull/'+metadata.NB).json()
    release.gates.notebook_identity(w,nb,verified['notebook']['executionEvidence'])
    out={'status':'PINNED_COHORT_VERIFIED','sourceCommit':SOURCE,'hfRevision':HF_REV,'kaggleVersion':44,'notebookVersion':24,'observedKaggleDefault':info['currentVersionNumber'],**verified}
    release.dump(WORK/'cohort-verification.json',out)
    return out

def desired(original,plan):
    m=copy.deepcopy(original)
    marker='<p><strong>Physician-reviewed current connected distributions — 2026-11-30.</strong>'
    hf=metadata.HUB+'/tree/'+HF_REV
    kg=metadata.KAGGLE+'/versions/44'
    viewer=metadata.HUB+'/viewer'
    source='https://github.com/medicaldoctor91/doctor-ghezelbaash/tree/'+SOURCE
    addition=marker+' Current verified website: <a href="'+metadata.SITE+'">'+metadata.SITE+'</a>; source <a href="'+source+'">'+SOURCE+'</a>; <a href="'+hf+'">Hugging Face pinned revision</a>; <a href="'+viewer+'">Dataset Viewer</a>; <a href="'+kg+'">Kaggle exact dataset version 44</a>; <a href="'+metadata.NOTEBOOK+'">Kaggle starter notebook</a> version 24, executed against dataset 44. Current retrieval distribution contains 125 physician-reviewed answer annotations, 31 scoped evidence bindings, and 994 query rows. The physician review is first-party, not independent peer review. The reviewed distribution is distinct from the DOI-archived scientific snapshot. All 43 original archive files and the separately identified technical supplement (44 files total) remain unchanged. Archive source eafb138d596a91504ed0af66e2557f52848e36b6, version 1.3.6+zenodo.1, DOI 10.5281/zenodo.24354791, and concept DOI 10.5281/zenodo.18765168 remain unchanged. Earlier connected-distribution paragraphs identify prior distributions, not the current retrieval package.</p>'
    if marker not in m['description']:
        m['description']+=addition
    else:
        assert addition in m['description'],'Unexpected existing current-cohort paragraph'
    related=m.setdefault('related_identifiers',[])
    existing={(x['identifier'],x['relation']) for x in related}
    for url,relation,kind in [(hf,'isSupplementedBy','dataset'),(kg,'isSupplementedBy','dataset'),(viewer,'isSupplementedBy',None),(source,'references','software'),(metadata.NOTEBOOK,'references','software-computationalnotebook')]:
        if (url,relation) not in existing:
            item={'identifier':url,'relation':relation,'scheme':'url'}
            if kind:item['resource_type']=kind
            related.append(item);existing.add((url,relation))
    assert {k:v for k,v in m.items() if k not in metadata.CHANGED_FIELDS}=={k:v for k,v in original.items() if k not in metadata.CHANGED_FIELDS}
    return m

if __name__=='__main__':
    WORK.mkdir(parents=True,exist_ok=True)
    metadata.guard_live_cohort=verify_cohort
    metadata.desired_metadata=desired
    metadata.run('preflight',ROOT,WORK/'prepared')
    metadata.run('publish',ROOT,WORK/'published',WORK/'prepared')
