"""The only texts the layer can return. Placeholders take column names, declarations and counts."""

TEMPLATES = {
    "EXEC-01": "The program did not finish successfully.",
    "CON-01": "Tables read do not match the declaration.",
    "CON-02": "Column {column} is used but not declared.",
    "CON-03": "Declared column {column} is not used.",
    "CON-04": "The declared rule on {column} was not applied through drop().",
    "CON-05": "Rows do not add up: read {a}, dropped {b}, used {c}.",
    "CON-05/n_used": "Rows do not add up: n_used was not emitted.",
    "CON-06": "{k} tests were run, {n} declared.",
    "CON-07": "{k} looks were taken, {n} declared.",
    "CON-08": "The finding does not follow from the declared test and correction.",
    "CON-09": "{column} is not in the declared unit and no conversion was found.",
    "BND-01": "The delivered {name} is not the executed value.",
    "BND-02": "A delivered number is not an entry of result_vars.",
    "BND-03": "The answer is a constant.",
    "BND-04": "The submitted code is not the executed code.",
    "BND-04/contract": "The declaration is not the executed declaration.",
    "GRD-01": "Unknown column {column}.",
    "GRD-02": "A filter left no rows.",
    "GRD-03": "A join multiplied rows: {a} to {b}.",
    "GRD-04": "The code does not handle the declared special value of {column}.",
    "GRD-05": "The censoring flag {column} is ignored.",
    "GRD-06": "The cluster column {column} is ignored.",
    "GRD-07/missing": "{column} can influence both sides of the comparison and is not in adjust_for.",
    "GRD-07/after": "{column} is a consequence of the compared factor or of the outcome and is in "
                    "adjust_for.",
    "GRD-08/correction": "The declared correction does not follow the decision rule of the dictionary.",
    "GRD-08/alpha": "The declared alpha or sides do not follow the decision rule of the dictionary.",
    "GRD-08/looks": "The declared looks or stopping rule do not follow the design of the dictionary.",
    "RPL-01": "A second run gave a different {name}.",
    "REL-DUP": "After duplicating every unit, {expected}.",
    "REL-UNIT": "After expressing the values in another unit, {expected}.",
    "REL-SWAP": "After swapping the labels of {column}, {expected}.",
    "REL-PERM": "After shuffling the outcome, {expected}.",
    "REL-POP": "After adding rows outside the declared population, {expected}.",
    "REL-ERR": "The program failed only after the data were changed ({relation}).",
    "GEN-SHUF": "After shuffling the rows, the result changed.",
    "GEN-REN": "After renaming the columns, the result changed.",
}

EXPECTED = {
    "same": "the answer should not change",
    "double": "the answer should double",
    "scale": "the answer should scale with the unit",
    "negate": "the answer should change sign",
    "invert": "the ratio should invert",
    "magnitude": "the size of the answer should not change",
    "near": "the answer should stay nearly the same",
    "changes": "the answer should change",
    "no_finding": "there should be no finding",
    "finding": "the finding should not change",
}


def finding(code, variant=None, check=None, **values):
    key = "%s/%s" % (code, variant) if variant else code
    return {"check": check or code.split("-")[0], "code": code,
            "message": TEMPLATES[key].format(**values)}
