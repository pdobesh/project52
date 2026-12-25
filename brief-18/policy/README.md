# Policy

`policy-v1.json` is the whole decision policy; `rl-ds-decide` carries it in its package.
`policy_sha256` is the SHA-256 of its canonical JSON (`b18_decide/canon.py`), so layout does not count.

|State|`certified`|`cutoff`|What the function does|
|---|---|---|---|
|draft (now)|`false`|null, and the hashes are null|escalates everything, `policy_invalid`, no record|
|certified|`true`|number|automates from the cut-off up|
|nothing certified|`false`|null|escalates everything|
|uncertified, drill only|`false`|the strictest cut-off|automates only for `source = drill`; every record says `certified = false`|

The hashes and the cut-off are filled in by the tool that certifies, never by hand. Further fields (for
example the list of cut-offs) are allowed and are part of the hash. The schemas in this folder,
`policy-v1.schema.json` and `decision-record-v1.schema.json`, are proposals until the owner approves the
names.
