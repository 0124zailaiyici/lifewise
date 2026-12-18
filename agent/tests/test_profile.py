import json

import app.profile as profile


def test_extract_profile(tmp_path, monkeypatch):
    monkeypatch.setattr(profile, "PROFILE_PATH", tmp_path / "seed.json")
    monkeypatch.setattr(profile, "RUNTIME_PATH", tmp_path / "runtime.json")

    result = profile.extract_profile(
        1, "我对花生过敏，不吃香菜，我只有电饭煲，预算 30"
    )

    assert "花生" in result["allergies"]
    assert "香菜" in result["dislikes"]
    assert result["equipment"] == ["电饭煲"]
    assert result["budget"] == 30


def test_runtime_does_not_modify_seed(tmp_path, monkeypatch):
    seed = tmp_path / "seed.json"
    seed.write_text('{"1": {"budget": 10}}', encoding="utf-8")
    monkeypatch.setattr(profile, "PROFILE_PATH", seed)
    monkeypatch.setattr(profile, "RUNTIME_PATH", tmp_path / "runtime.json")

    loaded = profile.load_profile(1)
    assert loaded["budget"] == 10

    profile.save_profile(1, {**loaded, "budget": 20})
    assert json.loads(seed.read_text(encoding="utf-8"))["1"]["budget"] == 10
    assert profile.load_profile(1)["budget"] == 20
