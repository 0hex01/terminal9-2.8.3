#!/usr/bin/python3
import os
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
LOADER = ROOT / "shell" / "terminal9-plugins.bash"


def plugin(directory, name, body):
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / name
    path.write_text(body)
    return path


def run_loader(env):
    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c", 'source "$1"; printf "%s|%s|%s|%s" '
         '"$PLUGIN_ORDER" "$PLUGIN_VALUE" "$TERMINAL9_PLUGIN_API_VERSION" "$PLUGIN_OVERRIDE"',
         "plugin-test", str(LOADER)],
        env=env, check=True, capture_output=True, text=True,
    )
    return result.stdout


def test_persistent_install_and_delete(root):
    source_file = plugin(
        root / "incoming", "persistent.bash",
        "persistent_plugin_function() { printf 'persistent-ok\\n'; }\n",
    )
    env = os.environ.copy()
    env["HOME"] = str(root / "home")
    env["XDG_CONFIG_HOME"] = str(root / "config")
    env.pop("TERMINAL9_RESOURCE_ROOT", None)
    env.pop("TERMINAL9_SOURCE_ROOT", None)
    env.pop("TERMINAL9_PLUGIN_DIR", None)
    installed = root / "config" / "terminal9" / "plugins" / source_file.name

    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c",
         'source "$1"; plugin "$2"; list plugins; persistent_plugin_function',
         "plugin-test", str(LOADER), str(source_file)],
        env=env, check=True, capture_output=True, text=True,
    )
    assert installed.is_file(), result.stdout
    assert installed.stat().st_mode & 0o777 == 0o600
    assert "Installed and loaded plugin:" in result.stdout
    assert str(installed) in result.stdout
    assert "persistent-ok" in result.stdout

    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c",
         'source "$1"; list plugins; persistent_plugin_function',
         "plugin-test", str(LOADER)],
        env=env, check=True, capture_output=True, text=True,
    )
    assert str(installed) in result.stdout
    assert "persistent-ok" in result.stdout

    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c",
         'source "$1"; delete plugins',
         "plugin-test", str(LOADER)],
        env=env, input="1\ny\n", check=True, capture_output=True, text=True,
    )
    assert not installed.exists()
    assert "Deleted persistent.bash" in result.stdout

    result = subprocess.run(
        ["bash", "--noprofile", "--norc", "-c",
         'source "$1"; declare -F persistent_plugin_function >/dev/null && exit 1; '
         'printf "plugin no longer loads\\n"',
         "plugin-test", str(LOADER)],
        env=env, check=True, capture_output=True, text=True,
    )
    assert result.stdout == "plugin no longer loads\n"


def main():
    with tempfile.TemporaryDirectory(prefix="terminal9-plugins-") as temp:
        root = Path(temp)
        resource = root / "resource" / "plugins"
        source = root / "source" / "plugins"
        extra = root / "extra"
        user = root / "config" / "terminal9" / "plugins"

        plugin(resource, "10-resource.bash",
               'PLUGIN_ORDER="${PLUGIN_ORDER}R"; PLUGIN_VALUE=resource\n')
        plugin(source, "10-source.bash",
               'PLUGIN_ORDER="${PLUGIN_ORDER}S"; PLUGIN_VALUE=source\n')
        plugin(extra, "10-extra.bash",
               'PLUGIN_ORDER="${PLUGIN_ORDER}E"; PLUGIN_VALUE=extra\n')
        plugin(user, "10-user.bash",
               'PLUGIN_ORDER="${PLUGIN_ORDER}U"; PLUGIN_VALUE=user\n')
        plugin(resource, "override.bash", "PLUGIN_OVERRIDE=resource\n")
        plugin(user, "override.bash", "PLUGIN_OVERRIDE=user\n")

        ignored = plugin(root, "ignored.bash",
                         'PLUGIN_SYMLINK=loaded\n')
        (resource / "20-symlink.bash").symlink_to(ignored)
        (resource / "30-ignored.sh").write_text("PLUGIN_EXTENSION=loaded\n")

        env = os.environ.copy()
        env.update({
            "HOME": str(root / "home"),
            "XDG_CONFIG_HOME": str(root / "config"),
            "TERMINAL9_RESOURCE_ROOT": str(resource.parent),
            "TERMINAL9_SOURCE_ROOT": str(source.parent),
            "TERMINAL9_PLUGIN_DIR": str(extra),
            "PLUGIN_ORDER": "",
            "PLUGIN_VALUE": "",
            "PLUGIN_OVERRIDE": "",
        })
        output = run_loader(env)
        assert output == "RSEU|user|1|user", output

        env["TERMINAL9_PLUGIN_DIR"] = str(resource)
        output = run_loader(env)
        assert output == "RSU|user|1|user", output

        check = subprocess.run(
            ["bash", "--noprofile", "--norc", "-c",
             'source "$1"; [[ ! ${PLUGIN_SYMLINK-} && ! ${PLUGIN_EXTENSION-} ]]',
             "plugin-test", str(LOADER)],
            env=env, check=False,
        )
        assert check.returncode == 0

        test_persistent_install_and_delete(root / "persistent-test")

    print("Terminal9 plugin loader tests passed")


if __name__ == "__main__":
    main()
