"""The committed figures of TALK.md are those of the committed code and data."""

from analysis import figures


def test_committed_figures_are_current(capsys):
    assert figures.main(["--check"]) == 0, capsys.readouterr().err
