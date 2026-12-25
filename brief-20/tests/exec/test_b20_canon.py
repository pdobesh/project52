import pytest

from b20_exec import canon


def test_one_hash_for_equal_values():
    assert canon.canonical_bytes({"a": 3}) == canon.canonical_bytes({"a": 3.0}) == b'{"a":3}\n'
    assert canon.canonical_bytes(-0.0) == b"0\n"
    assert canon.canonical_bytes(1.00000049) == b"1\n"


def test_numpy_scalars():
    np = pytest.importorskip("numpy")
    assert canon.result_vars({"a": np.float64(0.5), "b": np.bool_(True), "c": np.int64(2)}) == {
        "a": 0.5, "b": True, "c": 2}


@pytest.mark.parametrize("value", [
    {"a": float("nan")}, {"a": float("inf")}, {f"a{i}": i for i in range(51)}, {"a": "x" * 201},
    {"A": 1}, {"a": [1]}, {"a": None}, {"a": 2 ** 53 + 1}, [1]])
def test_result_vars_rules(value):
    with pytest.raises(canon.CanonError):
        canon.result_vars(value)


def test_contract_hash_uses_the_form_of_the_contract_module():
    contract = pytest.importorskip("b20_exec.contract")
    value = {"tables": ["b", "a"]}
    assert canon.contract_sha256(value) == canon.sha256_hex(contract.canonical_bytes(value))
