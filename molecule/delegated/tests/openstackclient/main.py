from ..util.util import get_ansible, get_variable

testinfra_runner, testinfra_hosts = get_ansible()


def test_function(host):
    # The osismclient wrapper needs an osismclient container, which the
    # molecule host does not have; the openstackclient container is still
    # deployed, so check the client in it directly.
    if get_variable(host, "openstackclient_wrapper_backend") == "osismclient":
        result = host.run("docker exec openstackclient openstack --version")
    else:
        result = host.run("openstack --version")
    assert result.rc == 0
    assert "openstack" in result.stdout
