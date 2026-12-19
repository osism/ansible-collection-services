# openstackclient

Installs the OpenStack client, either as a container (default) or as
distribution packages, and the `/usr/local/bin/openstack` wrapper.

## Wrapper backend

`openstackclient_wrapper_backend` selects what `/usr/local/bin/openstack` does
(container install type only):

| Value             | Behaviour                                                                  |
|-------------------|----------------------------------------------------------------------------|
| `osismclient`     | Runs `osism openstack --cloud <cloud> -- <arguments>`, or `osism openstack --no-cloud -- <arguments>`, in the `osismclient` container. |
| `openstackclient` | Runs `openstack <arguments>` in the `openstackclient` container (the previous wrapper, unchanged). |

Default: `osismclient` on hosts in the `manager` group, `openstackclient` on
all other hosts (the `osismclient` container exists only on the manager).

The `openstackclient` container reads credentials only from the mounted
`environments/openstack` directory: `clouds.yml` and a plain `secure.yml`. It
cannot read the vault-encrypted `secrets.yml`. On a configuration without a
plain `secure.yml` (the default from OSISM 11.1) it authenticates only
profiles that carry their credentials in `clouds.yml` or need no password.

With `osismclient`, `os_password_<cloud>` from the vault-encrypted
environment is used, so no `secure.yml` is needed. `--os-cloud` (anywhere on
the command line, `--os-cloud X` or `--os-cloud=X`) and `$OS_CLOUD` select the
cloud; the last `--os-cloud` wins. With neither, no cloud profile is
selected and no password is added (`--no-cloud`): authentication comes from
the options on the command line, as with the plain OpenStack client, e.g.
`--os-auth-type v3oidcpassword …` for a login through a federated identity
provider. A call that names no cloud and passes no credentials fails. All
other arguments are passed on unchanged.

The `osism` image must be the release that contains the python-osism
credential changes (the same OSISM release as this collection change).
v0.20261202.0 is only the floor at which the wrapper works at all, without
those fixes. An `osism` image without `--no-cloud` rejects every call that
names no cloud.

Setting the manager back to the previous wrapper is meant for two cases:
sites that pin the `osism` image to an older release and still keep a plain
`secure.yml`, and profiles with the `v3oidc` or `v3oidccode` auth type, which
come from keystoneauth-oidc and are only in the `openstackclient` image. The
OIDC auth types of keystoneauth1 itself (`v3oidcpassword`,
`v3oidcdeviceauthz`, `v3oidcclientcredentials`, `v3oidcaccesstoken`, …) work
with both. Without a plain `secure.yml` or credentials in `clouds.yml`, the
previous wrapper fails with "No password entered":

```yaml
openstackclient_wrapper_backend: openstackclient
```

An upgrade needs no extra step: the manager update brings the release's
`osism` image before `osism apply openstackclient` (OpenStack chapter of the
upgrade guide) installs the new wrapper.

### Differences with the `osismclient` backend

- Credential setup errors, and the warning when no credentials are configured,
  appear as osism log lines (timestamped, coloured) on stderr. stdout is
  untouched.
- When redis holds no vault password (after every manager container recreate,
  until `osism set vault password`), every `openstack` call that names a
  cloud aborts with the vault error. If a plain `secure.yml` is present, it
  falls back to that with a warning. Calls that name no cloud need no vault
  password.
- File arguments are paths inside the `osismclient` container: its working
  directory (`/`), `/opt/configuration` and `/data` (read-only).
- Input files move. The `openstackclient` container started in
  `/configuration` (the mounted `environments/openstack`), so a relative
  `--file foo.img` and `/configuration/foo.img` both read from there. Under
  `osismclient` both fail; use
  `/opt/configuration/environments/openstack/foo.img`.
- `--os-cloud` without a value (last word, `--os-cloud=` or `--os-cloud ""`)
  is an error (exit status 2) and the container is not called.
- stdin is attached only when run on a TTY, as before. Piping data into
  `openstack` through the wrapper is not supported; use `osism openstack`
  directly.
