import pytest

from NiimPrintX.nimmy import logger_config
from NiimPrintX.nimmy.helper import print_error


def test_messages_are_not_parsed_as_markup(capsys):
    print_error("[Errno 5] failed [/bold]")
    assert "[Errno 5] failed [/bold]" in capsys.readouterr().err


@pytest.mark.parametrize(("verbose", "has_file", "has_info"), [(0, False, False), (1, True, True)])
def test_log_file_only_when_verbose(tmp_path, monkeypatch, capsys, verbose, has_file, has_info):
    monkeypatch.chdir(tmp_path)
    logger_config.setup_logger(verbose)
    logger_config.get_logger().info("hello")
    logger_config.get_logger().remove()
    assert (tmp_path / "nimmy.log").exists() == has_file
    assert ("hello" in capsys.readouterr().err) == has_info
