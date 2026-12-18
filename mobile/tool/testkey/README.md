# Test signing key (NOT for Google Play)

`looprun-test.p12` signs debug builds and the CI test APK (`tool/patch_android.sh` sets it as the debug signing
config, and the unpatched release build type uses that config). Because every machine and CI use the same key,
Google sign-in needs only one fingerprint on the OAuth client of type Android:

- Package name: `app.looprun.looprun`
- SHA-1: `32:0D:05:C1:70:4F:23:B2:16:06:8A:B9:86:00:7D:46:35:56:37:26`
- SHA-256: `AC:E5:87:82:FB:FD:00:EA:20:BD:AF:7F:B4:B7:E3:DE:1A:0C:57:09:87:CA:F3:64:29:D2:B9:6D:F3:B1:2D:87`

Store type PKCS12, alias `looprun-test`, store and key password `looprun-test`.

This key is public (it is in a public repository), so anyone can sign an app with it. That is fine for testing,
but **before a public release remove this SHA-1 from the Android OAuth client** and keep only the Play App
Signing key's SHA-1. Play builds are signed by `release-android.yml` with the real upload key
(`tool/patch_signing.sh`), never with this one.

Check the fingerprint yourself:

```bash
keytool -list -v -keystore mobile/tool/testkey/looprun-test.p12 -storepass looprun-test -alias looprun-test
```
