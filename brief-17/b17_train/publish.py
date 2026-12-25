"""Upload a trained model and write its registry item (steps 1 and 5 of the plan).

Clients are injected: an S3 client (put_object, get_object) and a DynamoDB client
(put_item). Writes are create-only; a refused write of the same object is success,
so a stopped job can be run again. boto3 is imported only by the command line.

Between training and attestation of the manifest, set_attestation() puts the hash
of the real model bundle into manifest.json.
"""
import argparse
import json
from pathlib import Path

from b17_data.canonical import dumps, sha256_hex

SORT_KEY = "item_id"  # attribute name of the sort key in brief-16/infra/16-base/tables.tf


class PublishError(RuntimeError):
    pass


def _error_code(error) -> str:
    return getattr(error, "response", {}).get("Error", {}).get("Code", "")


def _put_once(s3, bucket, key, body) -> bool:
    """True if written, False if the key already exists (412)."""
    try:
        s3.put_object(Bucket=bucket, Key=key, Body=body, IfNoneMatch="*")
    except Exception as error:
        status = getattr(error, "response", {}).get("ResponseMetadata", {}).get("HTTPStatusCode")
        if _error_code(error) == "PreconditionFailed" or status == 412:
            print(f"already stored: {key}")
            return False
        raise
    return True


def publish_snapshot(snapshot_dir, s3, bucket) -> str:
    """snapshots/<snapshot_id>/, the manifest last."""
    root = Path(snapshot_dir)
    body = (root / "manifest.json").read_bytes()
    manifest = json.loads(body)
    prefix = f"snapshots/{manifest['snapshot_id']}/"
    files = []
    for entry in manifest["files"]:
        data = (root / entry["path"]).read_bytes()
        if sha256_hex(data) != entry["sha256"]:
            raise PublishError(f"snapshot file changed: {entry['path']}")
        files.append((entry["path"], data))
    for name, data in files:
        _put_once(s3, bucket, prefix + name, data)
    _put_once(s3, bucket, prefix + "manifest.json", body)
    return prefix


def set_attestation(out_dir, model_bundle) -> None:
    path = Path(out_dir) / "manifest.json"
    manifest = json.loads(path.read_bytes())
    manifest["attestation_sha256"] = sha256_hex(Path(model_bundle).read_bytes())
    path.write_bytes((dumps(manifest) + "\n").encode("utf-8"))


def publish_model(out_dir, model_bundle, manifest_bundle, s3, dynamodb, bucket, table) -> dict:
    """Upload in the order of the plan, then write version#<artefact_sha256>. Returns the item."""
    out = Path(out_dir)
    manifest_bytes = (out / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    model_bytes = (out / "model.onnx").read_bytes()
    oof_bytes = (out / "oof.ndjson").read_bytes()
    model_att = Path(model_bundle).read_bytes()
    manifest_att = Path(manifest_bundle).read_bytes()
    artefact = manifest["artefact_sha256"]
    if sha256_hex(model_bytes) != artefact:
        raise PublishError("model.onnx does not match artefact_sha256")
    if sha256_hex(model_att) != manifest["attestation_sha256"]:
        raise PublishError("model bundle does not match attestation_sha256")
    oof_name = f"oof-{sha256_hex(oof_bytes)}.ndjson"
    if oof_name not in [entry["path"] for entry in manifest["files"]]:
        raise PublishError("oof.ndjson does not match the manifest")

    prefix = f"models/{manifest['model_id']}/{artefact}/"
    for name, data in (
            ("model.onnx", model_bytes),
            (oof_name, oof_bytes),
            (f"attestation-model-{sha256_hex(model_att)}.jsonl", model_att),
            (f"attestation-manifest-{sha256_hex(manifest_att)}.jsonl", manifest_att)):
        _put_once(s3, bucket, prefix + name, data)
    manifest_key = prefix + "manifest.json"
    if not _put_once(s3, bucket, manifest_key, manifest_bytes):
        # An earlier attempt finished the upload: the item describes what is stored.
        stored = json.loads(s3.get_object(Bucket=bucket, Key=manifest_key)["Body"].read())
        if stored.get("artefact_sha256") != artefact or stored.get("model_id") != manifest["model_id"]:
            raise PublishError("the stored manifest describes another artefact")
        manifest = stored

    item = {name: manifest[name] for name in (
        "model_id", "artefact_sha256", "canonical_sha256", "snapshot_id", "git_commit", "created_at")}
    item.update(manifest_key=manifest_key, status="candidate")
    typed = {name: {"S": value} for name, value in item.items()}
    typed[SORT_KEY] = {"S": f"version#{artefact}"}
    try:
        dynamodb.put_item(TableName=table, Item=typed,
                          ConditionExpression="attribute_not_exists(model_id)")
    except Exception as error:
        if _error_code(error) != "ConditionalCheckFailedException":
            raise
        print("registry item already written")
    return item


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="python -m b17_train.publish")
    commands = parser.add_subparsers(dest="command", required=True)
    attest = commands.add_parser("set-attestation")
    attest.add_argument("--out", required=True)
    attest.add_argument("--model-bundle", required=True)
    upload = commands.add_parser("publish")
    for name in ("--snapshot", "--out", "--model-bundle", "--manifest-bundle", "--bucket"):
        upload.add_argument(name, required=True)
    upload.add_argument("--table", default="rl-ds-registry")
    args = parser.parse_args(argv)
    if args.command == "set-attestation":
        set_attestation(args.out, args.model_bundle)
        return
    import boto3
    s3 = boto3.client("s3", region_name="eu-north-1")
    publish_snapshot(args.snapshot, s3, args.bucket)
    publish_model(args.out, args.model_bundle, args.manifest_bundle, s3,
                  boto3.client("dynamodb", region_name="eu-north-1"), args.bucket, args.table)


if __name__ == "__main__":
    main()
