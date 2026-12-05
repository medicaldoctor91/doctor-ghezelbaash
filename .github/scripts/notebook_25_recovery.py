"""One reviewed notebook only, bound to the December 5 frozen release."""
import argparse
import concurrent.futures
import hashlib
import io
import json
from pathlib import Path
import zipfile

import coordinated_doi_release as gates
from kaggle_baseline import checksum_inventory
from mutable_platform_release import read
from platform_bundle import load
from sync_platform_machine_resources import kaggle_client

SOURCE = "abda9fcb52a4d255568fb10a0dbb9854e9a1c2c1"
HF = "f230e7ed9a8f27392f035f71d6921f886ef05da4"
FREEZE = "4120fe5595775d430b3e54297927d741536fa05beab95ecf7f2996e8903a5b95"
PLAN = "f6d588ec8c1c0a3685ccb8ddbf946ff73ae0262a1b4ea5bca3059e3e8d418684"
ARCHIVE = "eafb138d596a91504ed0af66e2557f52848e36b6"
API = "https://api.kaggle.com/v1/datasets/view/" + gates.KG
NOTEBOOK = "https://www.kaggle.com/api/v1/kernels/pull/" + gates.NB
DOWNLOAD = "https://www.kaggle.com/api/v1/datasets/download/" + gates.KG


def check_candidate(work):
    assert gates.sha(work/"frozen-sha256.json") == FREEZE
    assert gates.sha(work/"release-plan.json") == PLAN
    plan = load(work/"release-plan.json")
    assert plan["sourceCommit"] == SOURCE and plan["hfRevision"] == HF
    assert (plan["notebookPreviousVersion"], plan["notebookVersion"], plan["kaggleVersion"]) == (24, 25, 45)
    assert plan["archiveWrites"] is False and plan["archiveSourceCommit"] == ARCHIVE
    report = load(work/"preflight-report.json")
    assert report["status"] == "PASS" and report["plan"] == plan and report["frozenManifestSHA256"] == FREEZE
    gates.check_frozen(work)
    meta = load(work/"notebook/kernel-metadata.json")
    assert meta["id"] == gates.NB and meta["code_file"] == "starter.ipynb"
    assert meta["dataset_sources"] == [gates.KG+"/45"]
    assert gates.sha(work/"notebook/starter.ipynb") == gates.sha(work/"kaggle/starter.ipynb")
    assert report["localExecution"]["input_checksums_sha256"] == gates.sha(work/"kaggle/checksums.sha256")
    return load(work/"frozen-sha256.json")


def check_heads(work):
    web = read(gates.SITE+"release-provenance.json").content
    assert web == (work/"website/release-provenance.json").read_bytes() and json.loads(web)["sourceCommit"] == SOURCE
    assert read("https://huggingface.co/api/datasets/"+gates.HF).json()["sha"] == HF
    hub = read("https://huggingface.co/datasets/"+gates.HF+"/resolve/"+HF+"/release-provenance.json").content
    assert hub == (work/"hf-stage/release-provenance.json").read_bytes() and json.loads(hub)["sourceCommit"] == SOURCE
    kg = read(API).json()
    assert kg["currentVersionNumber"] == 45 and max(v["versionNumber"] for v in kg["versions"]) == 45
    assert any(v["versionNumber"] == 45 and v["status"].lower() == "ready" for v in kg["versions"])
    version = read(NOTEBOOK).json()["metadata"]["currentVersionNumber"]
    assert version in {24, 25}, ("Unexpected public notebook", version)
    return version


def check_zip(url, expected):
    data = read(url).content
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        files = [member for member in archive.infolist() if not member.is_dir()]
        assert len(files) == len(expected) and {f.filename for f in files} == set(expected)
        for f in files:
            assert hashlib.sha256(archive.read(f)).hexdigest() == expected[f.filename], f.filename
        checksums = checksum_inventory(archive.read("checksums.sha256"))
        assert checksums == {k:v for k,v in expected.items() if k != "checksums.sha256"}
        manifest = json.loads(archive.read("kaggle-manifest.json"))
        assert (manifest["desired_kaggle_version"],manifest["website_source_commit"],manifest["upstream_revision"]) == (45,SOURCE,HF)
    return {"zipSHA256":hashlib.sha256(data).hexdigest(),"filesMatchedFrozen":len(files),"packageChecksums":len(checksums)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work",type=Path)
    parser.add_argument("--publish-after-failed-job", type=Path)
    args = parser.parse_args()
    work = args.work
    frozen = check_candidate(work)
    before = check_heads(work)
    payload = {name:digest for name,digest in frozen["kaggle"].items() if name not in {"dataset-metadata.json","kernel-metadata.json"}}
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        exact, default = pool.map(lambda url:check_zip(url,payload), [DOWNLOAD+"?datasetVersionNumber=45",DOWNLOAD])
    result = {"sourceCommit":SOURCE,"hfRevision":HF,"kaggleVersion":45,"preflightRun":47552807399,
              "archiveWrites":False,"frozenManifestSHA256":FREEZE,"zipChecks":{"exact":exact,"default":default},
              "anonymousKaggleMetadata":"Separately tracked; this operation does not verify public settings parity.",
              "overallPublicationVerified":False}
    version = check_heads(work)
    if args.publish_after_failed_job:
        with zipfile.ZipFile(args.publish_after_failed_job) as evidence:
            failed = json.loads(evidence.read("kaggle-pending.json"))
            assert failed["status"]=="pending" and failed["reason"].startswith("AssertionError: Public Kaggle ")
            assert "notebook-submission-attempt.json" not in evidence.namelist()
            assert json.loads(evidence.read("release-plan.json")) == load(work/"release-plan.json")
        client = kaggle_client()
        gates.guard_owner(client,45)
        gates.check_frozen(work)
        # Kaggle may expose a new version to its owner before the anonymous pointer converges.
        # An existing execution is verified without creating another version.
        from kagglesdk.kernels.types.kernels_api_service import ApiGetKernelRequest
        request = ApiGetKernelRequest()
        request.user_name, request.kernel_slug = gates.NB.split("/")
        with client.build_kaggle_client() as api:
            owner_version = api.kernels.kernels_api_client.get_kernel(request).metadata.current_version_number
        assert owner_version in {24,25}, ("Unexpected owner notebook version",owner_version)
        if owner_version == 25 or version == 25:
            result["proof"] = gates.retry(work,"notebook",lambda:gates.verify_notebook(work,client),attempts=90)
        else:
            result["proof"] = gates.publish_notebook(work,client)
        gates.verify_notebook(work,client)
        assert check_heads(work)==25
        gates.guard_owner(client,45)
        gates.check_frozen(work)
        result["status"]="NOTEBOOK_25_VERIFIED"
    else:
        result.update(status="READ_ONLY_PREFLIGHT",notebookBefore=before,notebookAfter=version)
    gates.dump(work/"notebook-25-guard-results.json",result)
    print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
