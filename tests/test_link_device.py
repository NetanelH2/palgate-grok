import importlib.util
import os
import stat
import sys
import types

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api", "_palgate"))

import core  # noqa: E402

GATES = [{"id": "GATE1", "name1": "Front"}, {"id": "GATE2:2", "name1": "Back"}, {"id": "BT", "localOnly": True}]


@pytest.fixture
def link(monkeypatch, tmp_path):
    """The script with a fake QR library and a fake PalGate: nothing leaves the machine."""
    qr = types.SimpleNamespace(add_data=lambda d: None, print_ascii=lambda **k: None)
    monkeypatch.setitem(sys.modules, "qrcode", types.SimpleNamespace(QRCode=lambda **k: qr))
    spec = importlib.util.spec_from_file_location("link_device", os.path.join(ROOT, "scripts", "link_device.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def fake_get(path, token=None, timeout=10):
        if path.startswith("un/secondary/init/"):
            return {"user": {"id": "972500000000", "token": "ab" * 16}, "secondary": 1}
        return {"devices": GATES} if path == "devices" else {}

    monkeypatch.setattr(mod, "get", fake_get)
    monkeypatch.setattr(mod, "ENV_FILE", str(tmp_path / ".env.local"))
    return mod


def read_env(path):
    return dict(line.split("=", 1) for line in open(path).read().splitlines() if line and not line.startswith("#"))


def test_writes_a_config_the_server_accepts(link, monkeypatch, capsys):
    answers = iter(["0", "x", "3", "2"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    link.main()
    env = read_env(link.ENV_FILE)
    config = core.Config.from_env(env)
    assert (config.device_id, config.output_num, config.dry_run) == ("GATE2", 2, True)
    assert stat.S_IMODE(os.stat(link.ENV_FILE).st_mode) == 0o600
    out = capsys.readouterr().out
    assert env["MCP_SECRET"] not in out and env["PALGATE_SESSION_TOKEN"] not in out and env["PALGATE_PHONE"] not in out


def test_does_not_overwrite_an_existing_link(link):
    open(link.ENV_FILE, "w").write("keep")
    with pytest.raises(SystemExit):
        link.main()
    assert open(link.ENV_FILE).read() == "keep"


def test_env_example_has_every_name_and_no_values(link, monkeypatch):
    monkeypatch.setattr("builtins.input", lambda prompt: "1")
    link.main()
    example = read_env(os.path.join(ROOT, ".env.example"))
    assert set(example) == set(read_env(link.ENV_FILE))
    assert {k: v for k, v in example.items() if v} == {"DRY_RUN": "1"}
