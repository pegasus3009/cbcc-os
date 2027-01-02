# CBCC OS Windows code signing policy

Signing requires separate approval for this repository. A grant for upstream Javis OS does not establish approval for CBCC OS. If accepted under the foundation program, the required attribution is

> Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

## Scope and verification

The [desktop workflow](../.github/workflows/desktop-installers.yml) produces CBCCOS-Setup.exe. The [client workflow](../.github/workflows/cbcc-clients.yml) produces CBCC-Windows.exe. A signature covers the specific executable. It cannot authenticate code or packages fetched later. Both release jobs scan the Windows package with ClamAV. A clean scan does not establish safety.

Check the expected publisher against the approved certificate and verify Authenticode status. Compare SHA-256 against CBCCOS-Setup.exe.sha256 or the client release's SHA256SUMS.txt. Report any mismatch or detection through [SECURITY.md](../SECURITY.md).

The standalone setup fetches source into %USERPROFILE%\CBCCOS, installs missing prerequisites and downloads Python dependencies. AI tools and login startup with automatic recovery are opt-in on a fresh installation. Uninstall keeps user data. Existing startup tasks remain when reinstalling without selecting the option.

## Team roles

- Committers and reviewers must check installer inputs, dependencies and workflow changes through pull requests.
- Approvers must verify the repository, main commit, artifact and build before approving a signing request. Require MFA on both accounts. Record the authorized team in SignPath before enrollment.

## Privacy policy

CBCC OS will not transfer any information to other networked systems unless specifically requested by the user or the installer operator, subject to the automatic update checks and public downloads documented in [PRIVACY.md](../PRIVACY.md).

## For the maintainer: switching signing on

The workflow already contains the signing job (`sign-windows`). It stays off until the repository has, under **Settings, Secrets and variables, Actions**:

| Kind | Name | Value |
| --- | --- | --- |
| Secret | `SIGNPATH_API_TOKEN` | API token of a SignPath user allowed to submit signing requests |
| Variable | `SIGNPATH_ORGANIZATION_ID` | Organization ID from the SignPath dashboard |
| Variable | `SIGNPATH_PROJECT_SLUG` | Slug of the project at SignPath |
| Variable | `SIGNPATH_SIGNING_POLICY_SLUG` | Slug of the signing policy (usually `release-signing`) |
| Variable | `SIGNPATH_ARTIFACT_CONFIGURATION_SLUG` | Optional. Empty uses the project's default artifact configuration |
| Variable | `SIGNPATH_CLIENT_ARTIFACT_SLUG` | Separate ZIP configuration matching the single NSIS executable built by Tauri |
| Variable | `WINDOWS_REQUIRE_SIGNED` | Set to `true` to block unsigned replacements and unsigned client releases |

The artifact the workflow submits is the zip GitHub makes of one file, so the artifact configuration at SignPath is a `zip-file` holding the installer:

```xml
<?xml version="1.0" encoding="utf-8"?>
<artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
  <zip-file>
    <pe-file path="CBCCOS-Setup.exe">
      <authenticode-sign/>
    </pe-file>
  </zip-file>
</artifact-configuration>
```

Set WINDOWS_REQUIRE_SIGNED to true before distribution. Never share a private key, token or certificate password in chat. Keep the legacy PFX configuration unset when using SignPath.

Run Desktop installers on main with the test-signing policy to validate enrollment. The test artifact cannot be published as a trusted signature. For production configure the approved release policy and both artifact definitions. Run Desktop installers and CBCC OS clients on main. Approve both requests and verify both downloads. Without strict mode an unconfigured workflow can still publish an unsigned preview.
