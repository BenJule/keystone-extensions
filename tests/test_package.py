from keystone_extensions import __status__, __version__


def test_scaffold_version_and_status() -> None:
    assert __version__ == "0.1.0"
    assert __status__ == "pre-alpha"
