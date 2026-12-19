import shlex

import pytest
from ..util.util import get_ansible, get_variable

testinfra_runner, testinfra_hosts = get_ansible()


def check_openstackclient_install_type(host):
    if get_variable(host, "openstackclient_install_type") != "container":
        pytest.skip("openstackclient_install_type mismatch")


def test_openstackclient_directories(host):
    check_openstackclient_install_type(host)

    directories = [
        get_variable(host, "openstackclient_configuration_directory"),
        get_variable(host, "openstackclient_data_directory"),
        get_variable(host, "openstackclient_docker_compose_directory"),
    ]
    for directory in directories:
        dir = host.file(directory)
        assert dir.exists
        assert dir.is_directory
        assert dir.user == get_variable(host, "operator_user")
        assert dir.group == get_variable(host, "operator_group")
        assert dir.mode == 0o750


def test_docker_compose_file(host):
    check_openstackclient_install_type(host)

    docker_compose_file_path = f"{get_variable(host, 'openstackclient_docker_compose_directory')}/docker-compose.yml"
    docker_compose_file = host.file(docker_compose_file_path)
    assert docker_compose_file.exists
    assert not docker_compose_file.is_directory
    assert docker_compose_file.user == get_variable(host, "operator_user")
    assert docker_compose_file.group == get_variable(host, "operator_group")
    assert docker_compose_file.mode == 0o640


def test_openstackclient_service(host):
    check_openstackclient_install_type(host)

    service = host.service(get_variable(host, "openstackclient_service_name"))
    assert service.is_running
    assert service.is_enabled


def test_openstack_wrapper_script(host):
    check_openstackclient_install_type(host)

    wrapper_script_path = "/usr/local/bin/openstack"
    wrapper_script = host.file(wrapper_script_path)
    assert wrapper_script.exists
    assert wrapper_script.user == get_variable(host, "operator_user")
    assert wrapper_script.group == get_variable(host, "operator_group")
    assert wrapper_script.mode == 0o755


def test_ospurge_script_removed(host):
    check_openstackclient_install_type(host)

    ospurge_script = host.file("/usr/local/bin/ospurge")
    assert not ospurge_script.exists


def test_bash_completion_script(host):
    check_openstackclient_install_type(host)

    bash_completion_script = host.file("/etc/bash_completion.d/openstack")
    assert bash_completion_script.exists
    assert bash_completion_script.user == "root"
    assert bash_completion_script.group == "root"
    assert bash_completion_script.mode == 0o644


PREFIX = ["exec", "osismclient", "osism", "openstack"]
CALLED = "FAKE_DOCKER_CALLED"


def run_wrapper(host, args, env="", stdin="", fake_extra="", cmd=None):
    """Run the wrapper with a fake docker that prints one argument per line.

    The whole test is passed to the host as one shell string so that quoting
    stays under our control (host.run without extra arguments does no
    quoting). The fake docker leaves a marker file; if it exists afterwards,
    CALLED is written to stderr. cmd replaces the plain wrapper call, for
    tests that run the wrapper inside a shell loop.
    """
    quoted_args = " ".join(shlex.quote(a) for a in args)
    if cmd is None:
        cmd = f"/usr/local/bin/openstack {quoted_args}"
    script = f"""
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
cat > "$d/docker" <<'EOF'
#!/bin/sh
touch "$(dirname "$0")/called"
printf '%s\\n' "$@"
{fake_extra}
EOF
chmod +x "$d/docker"
export PATH="$d:$PATH"
{stdin}env {env} {cmd}
rc=$?
if [ -e "$d/called" ]; then echo {CALLED} >&2; fi
exit $rc
"""
    return host.run(script)


def wrapper_lines(host, args, **kwargs):
    result = run_wrapper(host, args, **kwargs)
    assert result.rc == 0, result.stderr
    return result.stdout.splitlines()


def check_wrapper_backend(host):
    check_openstackclient_install_type(host)
    if get_variable(host, "openstackclient_wrapper_backend") != "osismclient":
        pytest.skip("openstackclient_wrapper_backend mismatch")


def test_wrapper_plain(host):
    check_wrapper_backend(host)
    assert wrapper_lines(host, ["server", "list"]) == PREFIX + [
        "--no-cloud",
        "--",
        "server",
        "list",
    ]


def test_wrapper_own_auth_options_select_no_cloud(host):
    check_wrapper_backend(host)
    args = [
        "--os-auth-type",
        "v3oidcpassword",
        "--os-auth-url",
        "https://keystone.example.invalid/v3",
        "token",
        "issue",
    ]
    assert wrapper_lines(host, args) == PREFIX + ["--no-cloud", "--"] + args


def test_wrapper_empty_os_cloud_env_selects_no_cloud(host):
    check_wrapper_backend(host)
    lines = wrapper_lines(host, ["server", "list"], env="OS_CLOUD=")
    assert lines == PREFIX + ["--no-cloud", "--", "server", "list"]


@pytest.mark.parametrize(
    "args",
    [
        ["--os-cloud", "foo", "server", "list"],
        ["--os-cloud=foo", "server", "list"],
    ],
)
def test_wrapper_os_cloud_argument(host, args):
    check_wrapper_backend(host)
    assert wrapper_lines(host, args) == PREFIX + [
        "--cloud",
        "foo",
        "--",
        "server",
        "list",
    ]


def test_wrapper_os_cloud_env(host):
    check_wrapper_backend(host)
    lines = wrapper_lines(host, ["server", "list"], env="OS_CLOUD=bar")
    assert lines == PREFIX + ["--cloud", "bar", "--", "server", "list"]


def test_wrapper_os_cloud_argument_overrides_env(host):
    check_wrapper_backend(host)
    lines = wrapper_lines(
        host, ["--os-cloud", "foo", "server", "list"], env="OS_CLOUD=bar"
    )
    assert lines == PREFIX + ["--cloud", "foo", "--", "server", "list"]


def test_wrapper_os_cloud_last_wins_anywhere(host):
    check_wrapper_backend(host)
    lines = wrapper_lines(host, ["server", "--os-cloud", "a", "list", "--os-cloud=b"])
    assert lines == PREFIX + ["--cloud", "b", "--", "server", "list"]


def test_wrapper_other_arguments_unchanged(host):
    check_wrapper_backend(host)
    args = ["--debug", "server", "list", "--help", "-f", "json"]
    assert wrapper_lines(host, args) == PREFIX + ["--no-cloud", "--"] + args


def test_wrapper_argument_with_spaces_and_glob(host):
    check_wrapper_backend(host)
    args = ["server", "create", "--description", "a b *"]
    lines = wrapper_lines(host, args)
    assert lines == PREFIX + ["--no-cloud", "--"] + args
    assert "a b *" in lines


def test_wrapper_interactive_adds_tty(host):
    check_wrapper_backend(host)
    lines = wrapper_lines(host, ["server", "list"], env="INTERACTIVE=true")
    assert lines == [
        "exec",
        "-it",
        "osismclient",
        "osism",
        "openstack",
        "--no-cloud",
        "--",
        "server",
        "list",
    ]


def test_wrapper_parameters(host):
    check_wrapper_backend(host)
    lines = wrapper_lines(host, ["server", "list"], env="PARAMETERS='--user 1000'")
    assert lines[:4] == ["exec", "--user", "1000", "osismclient"]


@pytest.mark.parametrize(
    "args",
    [
        ["server", "list", "--os-cloud"],
        ["server", "list", "--os-cloud="],
        ["server", "list", "--os-cloud", ""],
    ],
)
def test_wrapper_os_cloud_without_value(host, args):
    check_wrapper_backend(host)
    result = run_wrapper(host, args, env="OS_CLOUD=bar")
    assert result.rc == 2
    assert "openstack: --os-cloud requires a value" in result.stderr
    assert CALLED not in result.stderr


def test_wrapper_non_interactive_has_no_stdin_flag(host):
    check_wrapper_backend(host)
    lines = wrapper_lines(host, ["server", "list"])
    assert "-i" not in lines
    assert "-it" not in lines


def test_wrapper_does_not_drain_stdin_in_loop(host):
    check_wrapper_backend(host)
    cmd = (
        "printf 'a\\nb\\n' | while read x; do "
        '/usr/local/bin/openstack server show "$x"; echo "got $x"; done'
    )
    # Like docker exec: stdin is read only when -i / -it was passed.
    drain = 'case " $* " in *" -i"*) cat >/dev/null;; esac'
    result = run_wrapper(host, [], fake_extra=drain, cmd=cmd)
    assert result.rc == 0, result.stderr
    assert "got a" in result.stdout.splitlines()
    assert "got b" in result.stdout.splitlines()
