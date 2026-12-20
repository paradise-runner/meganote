from meganote.cli import cli


def test_cli_offline_eval_returns_zero() -> None:
    assert cli(["eval", "--offline", "--quiet"]) == 0
