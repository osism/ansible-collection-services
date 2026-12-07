import json

from .util.util import get_ansible, get_variable, get_dist_role_variable

testinfra_runner, testinfra_hosts = get_ansible()


def test_rsyslog_package_installed(host):
    rsyslog_package_name = get_variable(host, "rsyslog_package_name")
    rsyslog_package = host.package(rsyslog_package_name)
    assert (
        rsyslog_package.is_installed
    ), f"Package {rsyslog_package_name} should be installed"


def test_rsyslog_service_running_and_enabled(host):
    rsyslog_service_name = get_variable(host, "rsyslog_service_name")
    rsyslog_service = host.service(rsyslog_service_name)
    assert (
        rsyslog_service.is_running
    ), f"Service {rsyslog_service_name} should be running"
    assert (
        rsyslog_service.is_enabled
    ), f"Service {rsyslog_service_name} should be enabled"


def test_rsyslog_configuration_files(host):
    with host.sudo("root"):
        rsyslog_conf_file = host.file("/etc/rsyslog.conf")

        assert rsyslog_conf_file.exists, "rsyslog.conf should exist"
        assert rsyslog_conf_file.is_file, "rsyslog.conf should be a file"
        assert rsyslog_conf_file.user == "root", "rsyslog.conf should be owned by root"
        assert (
            rsyslog_conf_file.group == "root"
        ), "rsyslog.conf should be in the root group"
        assert (
            rsyslog_conf_file.mode == 0o644
        ), "rsyslog.conf should have 0644 permissions"

        rsyslog_user = get_dist_role_variable(host, "__rsyslog_user")
        rsyslog_file_owner = "$FileOwner {}".format(rsyslog_user)

        assert "MODULES" in rsyslog_conf_file.content_string
        assert rsyslog_file_owner in rsyslog_conf_file.content_string

        # Check Fluentd and additional log server configurations if enabled
        rsyslog_fluentd = get_variable(host, "rsyslog_fluentd")
        rsyslog_additional_host = get_variable(host, "rsyslog_additional_host")

        if rsyslog_fluentd:
            fluentd_conf_file = host.file("/etc/rsyslog.d/70-fluentd.conf")
            assert fluentd_conf_file.exists, "70-fluentd.conf should exist"
            assert (
                fluentd_conf_file.mode == 0o644
            ), "70-fluentd.conf should have 0644 permissions"
            assert (
                fluentd_conf_file.user == "root"
            ), "70-fluentd.conf should be owned by root"
            assert (
                fluentd_conf_file.group == "root"
            ), "70-fluentd.conf should be in the root group"

        if rsyslog_additional_host:
            additional_log_server_conf_file = host.file(
                "/etc/rsyslog.d/71-additional-log-server.conf"
            )
            assert (
                additional_log_server_conf_file.exists
            ), "71-additional-log-server.conf should exist"
            assert (
                additional_log_server_conf_file.mode == 0o644
            ), "71-additional-log-server.conf should have 0644 permissions"
            assert (
                additional_log_server_conf_file.user == "root"
            ), "71-additional-log-server.conf should be owned by root"
            assert (
                additional_log_server_conf_file.group == "root"
            ), "71-additional-log-server.conf should be in the root group"


def test_workdir(host):
    path = get_dist_role_variable(host, "__rsyslog_workdir")
    f = host.file(path)
    assert f.exists
    assert f.is_directory


def test_function(host):
    with host.sudo():
        result = host.run("rsyslogd -N1 -f /etc/rsyslog.conf")
        assert result.rc == 0
        assert "config validation run" in result.stderr


# Binds UDP listeners on the given ports, sends one syslog line per case
# with logger and prints which cases reached which port.
FORWARD_PROBE = r"""
import json, socket, subprocess, sys, time, uuid

tag = uuid.uuid4().hex[:12]
socks = {}
for port in sys.argv[1:]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("127.0.0.1", int(port)))
    s.settimeout(0.2)
    socks[port] = s
cases = {
    "plain": (["-t", "bash"], "{m}"),
    "python3": (["-t", "python3"], "{m}"),
    "ansible": (["-t", "ansible-test.mod"], "Invoked with x={m}"),
    "python3-ansible": (["-t", "python3"], "ansible-test.mod Invoked with x={m}"),
    "python3.12-ansible": (
        ["-t", "python3.12"],
        "ansible-test.mod Invoked with x={m}",
    ),
    "target-log-info": (
        ["-t", "python3"],
        "ansible-test.mod deploy-42 Invoked with x={m}",
    ),
    "auth": (["-p", "authpriv.info", "-t", "sudo"], "{m}"),
}
for name, (args, text) in cases.items():
    subprocess.run(["logger"] + args + [text.format(m=tag + "-" + name)], check=True)
subprocess.run(["logger", "-t", "bash", tag + "-end"], check=True)
seen = {port: set() for port in socks}
deadline = time.time() + 30
while time.time() < deadline and not all("end" in v for v in seen.values()):
    for port, s in socks.items():
        try:
            data = s.recv(65535).decode(errors="replace")
        except socket.timeout:
            continue
        for name in list(cases) + ["end"]:
            if data.rstrip().endswith(tag + "-" + name):
                seen[port].add(name)
print(json.dumps({port: sorted(v) for port, v in seen.items()}))
"""


def test_forward_filter(host):
    rsyslog_fluentd = get_variable(host, "rsyslog_fluentd")
    rsyslog_additional_host = get_variable(host, "rsyslog_additional_host")
    if not (rsyslog_fluentd and rsyslog_additional_host == "127.0.0.1"):
        return

    fluentd_port = str(get_variable(host, "rsyslog_fluentd_port"))
    additional_port = str(get_variable(host, "rsyslog_additional_port"))

    result = host.run(
        f"python3 - {fluentd_port} {additional_port} <<'EOF'\n{FORWARD_PROBE}\nEOF"
    )
    assert result.rc == 0, result.stderr
    seen = json.loads(result.stdout)

    # Ansible module lines never leave the host; auth only where enabled
    assert seen[fluentd_port] == ["end", "plain", "python3"]
    assert seen[additional_port] == ["auth", "end", "plain", "python3"]
