# Fixtures of the LLM leg

`responses.json` holds hand-written answers in the shape of the Converse API. They are not recorded from the
model; the fixtures of the suite `b16-probe` confirm or correct the shape. Every case names the class that the
parser must return, `abstain` for an answer that cannot be read.
