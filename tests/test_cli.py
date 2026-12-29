import pytest

from epub_recommender.cli import main


def test_running_without_a_command_shows_help(capsys):
    assert main([]) == 0
    assert "usage: epub-recommender" in capsys.readouterr().out


def test_unknown_command_is_an_error(capsys):
    with pytest.raises(SystemExit) as stopped:
        main(["no-such-command"])
    assert stopped.value.code == 2
