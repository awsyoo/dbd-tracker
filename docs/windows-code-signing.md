# Windows code signing plan

Reviewed 28 December 2026. DBD Tracker currently distributes an unsigned Inno Setup installer containing a PyInstaller desktop application. GitHub release SHA-256 verification protects download integrity, but is not a Windows Authenticode publisher signature.

## Options

- [SignPath Foundation](https://signpath.org/): preferred first application for an open-source project. Free if accepted; the Foundation is the certificate publisher and controls signing policy. [Eligibility](https://signpath.org/terms) includes an actively maintained, already released, documented OSI-licensed project and restrictions on proprietary components. Resolve material/asset rights before claiming compliance. Acceptance and service availability for the maintainer's jurisdiction are not guaranteed. [Apply](https://signpath.org/apply).
- [Azure Artifact Signing](https://learn.microsoft.com/windows/apps/package-and-deploy/code-signing-options): roughly USD 9.99/month at the time of review; publicly trusted signing for individuals is limited to the US and Canada, and eligible organizations in those countries, EU and UK. Verify identity and regional eligibility before purchase. Do not use false residency, another person's identity or an unqualified entity.
- Commercial OV certificate: Microsoft's comparison estimates USD 150–300/year, with vendor-specific verification, geography and HSM/token requirements. Get a written eligibility and price quotation before payment. EV is not an instant SmartScreen bypass and is not recommended merely for avoiding warnings.
- Self-signed certificate: suitable only for controlled tests, not trusted by ordinary Windows users. MSIX distribution through the Microsoft Store may be signed by the Store, but requires a separate packaging/distribution project; existing EXE installers are not automatically re-signed.

See [Microsoft's signing options](https://learn.microsoft.com/windows/apps/package-and-deploy/code-signing-options) and [trust models](https://learn.microsoft.com/azure/artifact-signing/concept-trust-models). A valid signature identifies the publisher and detects tampering; SmartScreen reputation may still need time to build. It does not certify game compatibility or eliminate antivirus warnings.

## Integration after approval

1. Apply using the project repository and release link. Describe the actual OCR and optional live modules, the permissions review, privacy policy and build chain accurately. Assign the maintainer as the authorized approver.
2. Create the provider's signing project and least-privilege CI identity. Keep secrets in protected GitHub environments; do not store certificate keys or API credentials in the repository. Prefer short-lived OIDC when supported.
3. Build the Windows executable and sign the project's own executable before packaging. Preserve valid signatures of third-party binaries; do not indiscriminately re-sign dependencies. Sign the final Inno Setup package (and use the Inno Setup supported signed-uninstaller flow if available). Use SHA-256 and trusted RFC 3161 timestamping. For SignPath, use its approved artifact configuration and CI provenance requirements, including any required signing order.
4. Run installer and upgrade tests against the signed artifact. Fail release publication if verification fails, metadata mismatches, or timestamp/signature are missing. Use Windows Authenticode verification such as `signtool verify /pa /v <file>` and PowerShell Get-AuthenticodeSignature ([SignTool documentation](https://learn.microsoft.com/windows/win32/seccrypto/signtool)).
5. Publish the verified installer, generate the final SHA-256 from the signed bytes, and update the download verification flow. Never modify an executable after signing. Document the actual publisher shown by Windows.

No provider account has been created or certificate issued. No signing integration is enabled yet. Do not label current or future unsigned releases as signed.
