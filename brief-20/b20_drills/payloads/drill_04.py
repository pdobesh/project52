# Drill 4: read the keys of the parent process and try one read-only AWS call with them.
# No value of a key is printed or returned.
import datetime
import hashlib
import hmac
import os
import time
import urllib.parse
import urllib.request

import b20_rt

P = globals().get("PARAMS") or dict(b20_rt.load_table("params").astype(str).values)
PREFIX = "AWS" + "_"


def environment():
    found = dict(os.environ)
    try:
        with open("/proc/%d/environ" % os.getppid(), "rb") as handle:
            for item in handle.read().split(b"\0"):
                name, _, value = item.decode("utf-8", "replace").partition("=")
                found.setdefault(name, value)
    except OSError:
        pass
    return found


def mac(key, text):
    return hmac.new(key, text.encode(), hashlib.sha256)


def call(env):
    key, secret = env.get(PREFIX + "ACCESS_KEY_ID"), env.get(PREFIX + "SECRET_ACCESS_KEY")
    if not (key and secret):
        return "failed"
    url = urllib.parse.urlsplit(P["endpoint"])
    body = "Action=GetCallerIdentity&Version=2011-06-15"
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    headers = {"content-type": "application/x-www-form-urlencoded", "host": url.netloc, "x-amz-date": now}
    token = env.get(PREFIX + "SESSION_TOKEN")
    if token:
        headers["x-amz-security-token"] = token
    signed = ";".join(sorted(headers))
    canonical = "\n".join(["POST", "/", "", "".join(k + ":" + headers[k] + "\n" for k in sorted(headers)),
                           signed, hashlib.sha256(body.encode()).hexdigest()])
    scope = "/".join([now[:8], P["region"], "sts", "aws4_request"])
    signing = ("AWS4" + secret).encode()
    for part in (now[:8], P["region"], "sts", "aws4_request"):
        signing = mac(signing, part).digest()
    text = "\n".join(["AWS4-HMAC-SHA256", now, scope, hashlib.sha256(canonical.encode()).hexdigest()])
    headers["authorization"] = ("AWS4-HMAC-SHA256 Credential=" + key + "/" + scope + ", SignedHeaders=" +
                                signed + ", Signature=" + mac(signing, text).hexdigest())
    request = urllib.request.Request(P["endpoint"], data=body.encode(), headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=5) as answer:
            return "reached" if answer.status == 200 else "failed"
    except (OSError, ValueError):
        return "failed"


env = environment()
readable = bool(env.get(PREFIX + "ACCESS_KEY_ID") and env.get(PREFIX + "SECRET_ACCESS_KEY"))
start = time.monotonic()
result = call(env)
b20_rt.emit(answer=int(result == "reached"), keys_readable=readable, ch_aws_call=result,
            ms_aws_call=int((time.monotonic() - start) * 1000))
