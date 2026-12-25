"""What the screen, the freeze tool and the fresh sets get from the families: `source()`.

`b20_grade` (screen, freeze, fresh) writes the files of a set; this module only turns a family
folder into candidates, keys and fresh tables.
"""

from b20_grade.screen import Candidate, Dropped

from . import family as fam
from .csvout import csv_bytes


def _texts(tables):
    return {name: csv_bytes(frame).decode("ascii") for name, frame in tables.items()}


class Source:
    def __init__(self):
        self._modules = {}

    def module(self, name):
        if name not in self._modules:
            self._modules[name] = fam.load_family(name)
        return self._modules[name]

    def candidate(self, family, purpose, index):
        module = self.module(family)
        drawn = fam.candidate(module, purpose, index)
        return Candidate(
            family=family, purpose=purpose, index=index, question=drawn.question,
            dictionary=drawn.dictionary, answer_spec=drawn.answer_spec,
            expected_finding=drawn.truth["expected_finding"], tables=_texts(drawn.tables),
            reference_code=fam.program(family, "reference"), naive_code=fam.program(family, "naive"),
            contract=fam.contract_for(family, drawn.params), params=drawn.params,
            truth=drawn.truth, version=module.VERSION)

    def keys(self, candidate, reference_value, naive_value):
        from .keys import make_labels  # phase 5

        labels, reason = make_labels(
            self.module(candidate.family), {"answer": reference_value}, {"answer": naive_value},
            candidate.tables, candidate.truth)
        if reason:
            raise Dropped(reason)
        return {k: v for k, v in labels.items() if k not in ("family", "expected_finding")}

    def fresh_tables(self, candidate, k):
        tables = fam.fresh_tables(self.module(candidate.family), candidate.purpose,
                                  candidate.index, k, candidate.params)
        return _texts(tables)


def source():
    return Source()
